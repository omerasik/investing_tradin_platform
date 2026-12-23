import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

import { startStubApi, type StubApi, type StubMode } from "./support/review-stub-api";

// Browser-level acceptance of the evidence-review pages against a deterministic stub of the
// protected API (see support/review-stub-api.ts). Covers authenticated, populated, empty,
// unavailable and contract-violating states, plus navigation and the no-verdict / no-order
// boundary.

const viewToken = "review-stub-view-token"; // pragma: allowlist secret
const FORBIDDEN_CONTROL = /execute|trade|buy|sell|order|rank|score|recommend/i;

let stub: StubApi;

test.beforeAll(async () => {
  stub = await startStubApi();
});
test.afterAll(async () => {
  await stub.close();
});

async function signIn(page: Page, mode: StubMode) {
  stub.setMode(mode);
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

async function expectNoActionControls(page: Page) {
  await expect(page.getByRole("main").getByRole("button", { name: FORBIDDEN_CONTROL })).toHaveCount(0);
  await expect(page.getByText("Live trading: disabled").first()).toBeVisible();
}

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(results.violations).toEqual([]);
}

const PAGES = [
  { path: "/opportunities", title: "Review queue", marker: '[data-opportunity-state="AVAILABLE"]', hash: "[data-content-hash]", empty: /Nothing is waiting for review|could not be built/, unavailable: "could not be read" },
  { path: "/pit-coverage", title: "Data coverage", marker: '[data-pit-state="AVAILABLE"]', hash: "[data-content-hash]", empty: "No instrument is listed", unavailable: "The coverage could not be read" },
  { path: "/campaign-summary", title: "Research campaigns", marker: '[data-campaign-state="AVAILABLE"]', hash: "[data-content-hash]", empty: "Nothing is estimated in its place", unavailable: "The summary is unavailable" },
] as const;

test.describe("unauthenticated access", () => {
  for (const { path } of [...PAGES, { path: "/watchlist" }]) {
    test(`${path} redirects to /login`, async ({ page }) => {
      await page.goto(path);
      await expect(page).toHaveURL(/\/login/);
    });
  }
});

test.describe("evidence-review states", () => {
  for (const { path, title, marker, hash, empty, unavailable } of PAGES) {
    test(`${path} populated renders the read-only page`, async ({ page }) => {
      await signIn(page, "populated");
      await page.goto(path);
      await expect(page.getByRole("heading", { name: title, level: 1 })).toBeVisible();
      await expect(page.locator(marker).first()).toBeVisible();
      await expect(page.locator(hash)).toHaveText(/^[0-9a-f]{64}$/);
      await expectNoActionControls(page);
      await expectAccessible(page);
    });

    test(`${path} empty says so without inventing evidence`, async ({ page }) => {
      await signIn(page, "empty");
      await page.goto(path);
      await expect(page.getByRole("heading", { name: title, level: 1 })).toBeVisible();
      await expect(page.getByRole("main")).toContainText(empty);
      await expect(page.getByRole("main").getByRole("table")).toHaveCount(0);
      await expectNoActionControls(page);
      await expectAccessible(page);
    });

    test(`${path} backend unavailable is said, never empty or ready`, async ({ page }) => {
      await signIn(page, "unavailable");
      await page.goto(path);
      await expect(page.getByRole("main")).toContainText(unavailable);
      await expect(page.getByRole("main").getByRole("table")).toHaveCount(0);
      await expect(page.getByRole("main")).not.toContainText("Dashboard evidence unavailable.");
      await expectNoActionControls(page);
    });

    test(`${path} refuses a response that breaks the contract`, async ({ page }) => {
      await signIn(page, "invalid");
      await page.goto(path);
      await expect(page.getByRole("main")).toContainText(/did not match the expected|did not have the expected form/);
      await expect(page.getByRole("main").getByRole("table")).toHaveCount(0);
    });
  }

  test("/opportunities populated lists missing evidence and owner gates, no ranking", async ({ page }) => {
    await signIn(page, "populated");
    await page.goto("/opportunities");
    const table = page.getByRole("region", { name: "Review queue table" });
    await expect(table).toContainText("ETHUSDT");
    await expect(table).toContainText("SOLUSDT");
    await expect(table).toContainText("Not validated");
    await expect(page.locator("[data-missing-evidence]").first()).toBeVisible();
    await expect(page.getByText("Alphabetical order, not a preference.", { exact: false })).toBeVisible();
    await expect(page.getByRole("note")).toContainText("no ranking");
  });

  test("/pit-coverage shows UNASSESSED staleness as-is and no readiness claim", async ({ page }) => {
    await signIn(page, "populated");
    await page.goto("/pit-coverage");
    await expect(page.locator("[data-staleness-thresholds]")).toContainText("No age limit is set");
    await expect(page.locator('td[data-status="PRESENT"][data-staleness="UNASSESSED"]').first()).toBeVisible();
    await expect(page.locator('td[data-status="MISSING"]').first()).toBeVisible();
    await expect(page.getByRole("note")).toContainText("does not say that the data is enough for a decision");
    expect(stub.requests.filter((request) => request.includes("pit-evidence-coverage")).every((request) => !request.includes("stale_after_hours"))).toBe(true);
  });

  test("/campaign-summary labels GROSS_NON_PROMOTABLE and carries no verdict", async ({ page }) => {
    await signIn(page, "populated");
    await page.goto("/campaign-summary");
    await expect(page.locator('[data-campaign-label="GROSS_NON_PROMOTABLE"]')).toBeVisible();
    await expect(page.locator("[data-denominator]")).toContainText("12");
    await expect(page.getByRole("note")).toContainText("No verdict");
    await expect(page.locator("[data-verdict], [data-rank], [data-score]")).toHaveCount(0);
  });

  test("/watchlist shows the OR-9 gate OPEN and the unresolved codes, with no alert controls", async ({ page }) => {
    await signIn(page, "populated");
    await page.goto("/watchlist");
    await expect(page.locator('[data-watchlist-gate="OPEN"]')).toContainText("OR-9");
    await page.getByRole("main").getByText("Record details").click();
    await expect(page.locator('[data-unresolved-code="MISSING_OWNER_WATCH_SELECTION_OR_9"]')).toBeVisible();
    await expect(page.locator('[data-unresolved-code="MISSING_OWNER_APPROVAL_OR_9"]')).toBeVisible();
    await expect(page.getByRole("note")).toContainText("no alerts");
    await expect(page.getByRole("main").getByRole("button")).toHaveCount(0);
    await expect(page.getByRole("main").getByRole("form")).toHaveCount(0);
    await expectAccessible(page);
  });

  test("/watchlist fails closed when the gate cannot be read", async ({ page }) => {
    for (const mode of ["empty", "unavailable", "invalid"] as const) {
      await signIn(page, mode);
      await page.goto("/watchlist");
      await expect(page.locator('[data-watchlist-gate="UNAVAILABLE"]')).toContainText("not assumed satisfied");
      await expect(page.locator('[data-watchlist-gate="SATISFIED"]')).toHaveCount(0);
      await page.context().clearCookies();
    }
  });
});

test.describe("navigation", () => {
  test("sidebar and cross-links reach every evidence-review screen", async ({ page }) => {
    await signIn(page, "populated");
    // The sidebar marks the area; an area with several pages shows them as tabs.
    const main = page.getByRole("navigation", { name: "Main" });
    for (const [href, area, tab] of [
      ["/pit-coverage", "Data", "Coverage"], ["/campaign-summary", "Strategy lab", "Campaigns"],
      ["/opportunities", "Theses", "Review queue"], ["/watchlist", "Watchlist", null],
    ] as const) {
      await page.goto(href);
      await expect(main.getByRole("link", { name: area, exact: true })).toHaveAttribute("aria-current", /^(page|true)$/);
      if (!tab) continue;
      const tabs = page.getByRole("navigation", { name: `${area} pages` });
      await expect(tabs.getByRole("link", { name: tab, exact: true })).toHaveAttribute("href", href);
      await expect(tabs.getByRole("link", { name: tab, exact: true })).toHaveAttribute("aria-current", "page");
    }
    // Every data page is one tab away. None of them invents a result when its evidence cannot be read.
    await page.goto("/pit-coverage");
    for (const [tab, url, title] of [
      ["Sources", /\/markets/, "Data sources"], ["Recordings", /\/evidence/, "Recordings"], ["Quality", /\/data-health/, "Data quality"],
      ["Features", /\/features/, "Features"], ["Coverage", /\/pit-coverage/, "Data coverage"],
    ] as const) {
      await page.getByRole("navigation", { name: "Data pages" }).getByRole("link", { name: tab, exact: true }).click();
      await expect(page).toHaveURL(url);
      await expect(page.getByRole("heading", { name: title, level: 1 })).toBeVisible();
      if (tab === "Coverage") continue;
      await expect(page.getByRole("main")).toContainText("could not be read");
      // The stub serves the stored datasets and nothing else of these pages.
      await expect(page.getByRole("main").getByRole("table")).toHaveCount(tab === "Sources" ? 1 : 0);
    }
  });

  test("/data-health says that unread checks are unknown, never passed or zero", async ({ page }) => {
    await signIn(page, "unavailable");
    await page.goto("/data-health");
    await expect(page.getByRole("region", { name: "Summary" })).toContainText("It is not known whether the data is good.");
    await expect(page.getByRole("main")).not.toContainText(/pass|healthy|\b0\b/i);
  });
});
