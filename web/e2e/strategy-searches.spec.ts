import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const SHOTS = process.env.PLANNER_SCREENSHOT_DIR ?? "test-results";

/** A real search writes the report, the page takes it, shows what it rejected and notices prices that nobody counted. */
test("reports of searches are added, refused when changed, and read", async ({ page }) => {
  const folder = mkdtempSync(path.join(tmpdir(), "searches-"));
  const [first, second] = ["first.json", "second.json"].map((name) => path.join(folder, name));
  // The name is new in every run, so a repeated run adds its own searches. The prices and the results stay the same.
  const market = `E2E ${Date.now().toString(36)}`;
  [first, second].forEach((file, index) => execFileSync("python", ["e2e/support/search_report.py", file, market, String(index + 1)]));
  const report = JSON.parse(readFileSync(first, "utf8"));
  expect(report.candidates).toBeGreaterThan(0);
  const altered = path.join(folder, "altered.json");
  writeFileSync(altered, readFileSync(first, "utf8").replace(/"candidates": \d+/, '"candidates": 53'));

  const foreign = async () => (await page.request.post("/api/strategy-searches", { data: { report: "{}" }, headers: { origin: "http://other.example" } })).status();
  expect(await foreign()).toBe(401);
  await page.goto("/login");
  await page.getByLabel("Operator Access Credential").fill(viewToken);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  expect(await foreign()).toBe(403);

  await page.goto("/strategy-lab/searches");
  await page.getByTestId("report-file").setInputFiles(altered);
  await expect(page.getByRole("alert").filter({ hasText: "was changed after the search wrote it" })).toBeVisible();
  await page.getByTestId("report-file").setInputFiles(first);
  await expect(page).toHaveURL(new RegExp(`/strategy-lab/searches/${report.campaign_hash}$`));
  await expect(page.getByTestId("search-outcome")).toContainText(`${report.results.length} ideas were tried`);
  await expect(page.getByTestId("candidate")).toHaveCount(report.candidates);
  await page.getByTestId("candidate").first().click();
  await expect(page.getByText("How often luck does as well").first()).toBeVisible();
  await expect(page.getByText("Yearly cost of holding")).toBeVisible();

  // Another ledger, the same prices: neither search counted the other.
  await page.goto("/strategy-lab/searches");
  await page.getByTestId("report-file").setInputFiles(second);
  await expect(page.getByTestId("uncounted")).toBeVisible();
  await expect(page.getByTestId("related-searches")).toContainText("neither knew the other");
  await expect(page.getByText("The venue's dated funding payments")).toBeVisible(); // this one was charged a funding history
  await expect(page.getByText("Yearly cost of holding")).toHaveCount(0);

  const link = page.getByTestId("reason-filter").getByRole("link", { name: /^Not better than luck \(/ });
  const count = Number(/\((\d+)\)/.exec((await link.textContent()) ?? "")?.[1]);
  await link.click();
  await expect(link).toHaveAttribute("aria-current", "true");
  await expect(page.getByTestId("rejected-ideas").locator("tbody tr")).toHaveCount(Math.min(count, 50));

  for (const [url, name] of [[page.url(), "search"], ["/strategy-lab/searches", "searches"]]) {
    await page.goto(url);
    if (name === "search") await page.getByTestId("candidate").first().click();
    for (const theme of ["dark", "light"]) {
      await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
      for (const width of [1440, 390]) {
        await page.setViewportSize({ width, height: 900 });
        expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
        await page.screenshot({ path: `${SHOTS}/${name}-${theme}-${width}.png`, fullPage: true });
      }
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect(results.violations).toEqual([]);
    }
  }
});
