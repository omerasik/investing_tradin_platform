import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const viewToken = process.env.TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN ?? "module1b-view-token";
const dashboardUrl = process.env.DASHBOARD_URL ?? "http://127.0.0.1:3000";

test.describe("Module 2B-1 Professional Market & Data Workspaces", () => {
  test("/markets workspace renders the public-data scope, timing ceilings, sealed datasets, and passes WCAG a11y", async ({
    browser,
  }) => {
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

    await page.goto("/markets");
    await expect(page).toHaveURL(/\/markets/);
    await expect(page.getByRole("heading", { name: "Data sources", level: 1 })).toBeVisible();

    // Phase R5 UI-1: public market data is authorized; broker/account/order access is not.
    // The page used to claim "zero external market feeds authorized", which stopped being
    // true when the public Bybit V5 paths were authorized.
    await expect(page.getByText("Only free, public market data is used.")).toBeVisible();
    await expect(page.getByText("No broker account, no paid data and no orders are connected.")).toBeVisible();
    await expect(page.getByText("Zero external market feeds authorized")).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "Price sources" })).toBeVisible();
    // The exact ceiling stays on each row; the reader sees it in words.
    const sources = page.getByRole("region", { name: "Price sources" });
    await expect(sources.locator('tr[data-tier="T4_FIRST_PARTY_CAPTURE"]').first()).toContainText("Time of arrival here");
    await expect(sources.locator('[title="UNSET_PENDING_OWNER_DECISION_OR_5"]').first()).toHaveText("Waiting for the owner's decision (OR-5)");
    await expect(page.getByRole("heading", { name: /^Sealed datasets/ })).toBeVisible();

    // Verify provenance panel
    await expect(page.getByText("Authority Provenance & Verification")).toBeVisible();

    // Verify zero live trading / execution controls
    await expect(page.getByRole("button", { name: /execute|trade|buy|sell/i })).toHaveCount(0);

    // Accessibility scan
    const a11yResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/evidence workspace shows timing ceilings, capture availability and catalogs without claiming verdicts", async ({
    browser,
  }) => {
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

    await page.goto("/evidence");
    await expect(page.getByRole("heading", { name: "Recordings", level: 1 })).toBeVisible();
    // Capture availability is reported honestly whether or not this host holds an archive.
    for (const name of ["Live recordings", "Sealed recording days", "Public trade archive", "Research files"]) {
      await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
    }
    // What each source can prove is one page away, not repeated here.
    await expect(page.getByRole("main").getByRole("link", { name: "Sources", exact: true })).toHaveAttribute("href", "/markets");
    await expect(page.getByRole("button", { name: /execute|trade|buy|sell/i })).toHaveCount(0);

    const a11yResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/chart workspace names its claim ceiling or states that nothing is catalogued, and passes a11y", async ({
    browser,
  }) => {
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

    await page.goto("/chart");
    // The heading is the charted instrument, or "Charts" when nothing is charted; both say the data is not live.
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByText(/Not a live price|Not live prices|Never live prices/).first()).toBeVisible();
    const series = page.getByRole("article", { name: "Chart Series" });
    await expect(series).toBeVisible();
    // Either a series with its claim ceiling, or an honest empty catalogue -- never a bare chart.
    await expect(page.getByText(/CLAIM CEILING: |No chartable bar frame is catalogued/).first()).toBeVisible();
    await expect(page.getByRole("button", { name: /execute|trade|buy|sell/i })).toHaveCount(0);

    const a11yResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/strategy-lab lists studies read-only, keeps net profitability unavailable, and passes a11y", async ({
    browser,
  }) => {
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

    await page.goto("/strategy-lab");
    await expect(page.getByRole("heading", { name: "Strategy lab", level: 1 })).toBeVisible();
    const studies = page.getByRole("region", { name: "Studies", exact: true });
    // Either recorded studies (each with its economics restated) or an honest empty state.
    await expect(studies.getByRole("link").or(studies.getByText("No study is recorded yet.")).first()).toBeVisible();
    const study = page.getByRole("article", { name: "Study", exact: true });
    expect(await study.count()).toBe(await studies.getByRole("link").count() ? 1 : 0);
    const economics = page.getByRole("region", { name: "Economics" });
    if (await economics.count()) {
      await expect(economics).toContainText("Net profitability");
      await expect(economics.locator('[data-economics="net"]')).toContainText("Not available");
      await expect(economics.locator('[data-economics="verified"]')).toContainText("Not available");
    }
    if (await study.count()) {
      // The cost limit is never presented as a cost or a profit, and no map is chosen for the operator.
      await expect(study).toContainText("Before costs");
      const parts = study.getByRole("navigation", { name: "Parts of this study" });
      await parts.getByRole("link", { name: "Cost limit" }).click();
      await expect(study).toContainText("It is not an estimate of real costs.");
      await parts.getByRole("link", { name: "Settings" }).click();
      await expect(study.getByText("Choose a result and two settings")).toBeVisible();
      await expect(study.getByRole("region", { name: "Settings map" })).toHaveCount(0);
      await expect(study).not.toContainText(/best variant:|profitable|validated/i);
    }
    await expect(page.getByRole("button", { name: /execute|trade|buy|sell|open holdout|promote|run search/i })).toHaveCount(0);

    const a11yResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/terminal walks the research workflow, restates every claim, offers only gated commands, and passes a11y", async ({
    browser,
  }) => {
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

    const checkA11y = async () => {
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect(results.violations).toEqual([]);
      await expect(page.getByRole("button", { name: /execute|trade|buy|sell|open holdout|promote/i })).toHaveCount(0);
    };

    await page.goto("/terminal");
    await expect(page.getByRole("heading", { name: "Candidate review", level: 1 })).toBeVisible();
    // The sidebar reaches the chart and the strategy lab; candidate review is one of the lab's pages.
    const main = page.getByRole("navigation", { name: "Main" });
    await expect(main.getByRole("link", { name: "Charts", exact: true })).toHaveAttribute("href", "/chart");
    await expect(main.getByRole("link", { name: "Strategy lab", exact: true })).toHaveAttribute("aria-current", /^(page|true)$/);
    const labTabs = page.getByRole("navigation", { name: "Strategy lab pages" });
    await expect(labTabs.getByRole("link", { name: "Studies", exact: true })).toHaveAttribute("href", "/strategy-lab");
    const parts = page.getByRole("navigation", { name: "Candidate review parts" });
    await expect(parts.getByRole("link")).toHaveText(["Next steps", "Compare", "Candidates", "Paper", "Commands"]);
    await expect(parts.getByRole("link", { name: "Next steps" })).toHaveAttribute("aria-current", "page");

    // Next steps: every step answered ready or blocked, with the owner's open decisions and the recorded codes.
    const readiness = page.getByRole("region", { name: "Activation readiness" });
    await expect(readiness.locator("[data-readiness]")).toHaveCount(6);
    const paperStep = readiness.locator('[data-readiness="paper_incubation"]');
    await expect(paperStep).toHaveAttribute("data-status", "BLOCKED");
    await expect(paperStep).toContainText("(OR-7)");
    await paperStep.getByText("Details", { exact: true }).click();
    await expect(paperStep).toContainText("BLOCKED_OWNER_DECISION_OR_7");
    await expect(page.getByRole("region", { name: "Owner decisions" })).toContainText("(OR-11)");
    await checkA11y();

    // Compare: nothing is ranked by default; the operator selects studies, the result and any order explicitly.
    await parts.getByRole("link", { name: "Compare" }).click();
    await expect(page).toHaveURL(/view=compare/);
    const compare = page.locator("#compare");
    const selection = compare.getByRole("form", { name: "Candidate comparison selection" });
    await expect(selection).toBeVisible();
    await expect(compare).toContainText("no composite score and no default ranking");
    await expect(compare.getByLabel("Order by")).toHaveValue("");
    await expect(compare.getByRole("region", { name: "Candidate comparison table" })).toHaveCount(0);
    const studyChoices = selection.getByRole("checkbox");
    if (await studyChoices.count()) {
      await studyChoices.first().check();
      await selection.getByRole("button", { name: "Compare", exact: true }).click();
      await expect(page).toHaveURL(/compare_study=/);
      // Either the side-by-side table with its stages kept apart, an honest empty set, or the read's own state.
      await expect(compare.getByText(/before costs, in no order|no chosen candidates|could not be read/i).first()).toBeVisible();
      const table = compare.getByRole("region", { name: "Candidate comparison table" });
      if (await table.count()) {
        await expect(table.locator("[data-stage-row]")).toHaveCount(12);
        await expect(table.locator('[data-stage-row="WALK_FORWARD"]')).toContainText("not a validation");
        await expect(table.locator('[data-stage-row="VALIDATION"]')).toContainText("Not opened yet");
        await expect(table.locator('[data-stage-row="ECONOMICS"]')).toContainText("Before costs");
        // Paper results are a return per unit traded, never money.
        await expect(table.locator('[data-stage-row="PAPER"]')).toContainText("not money");
        await checkA11y();
        // One candidate: parity and funding that are not stored read "Nothing stored", never "Incomplete".
        await table.getByRole("link", { name: /^Review / }).first().click();
        const candidate = page.getByRole("article", { name: "Selected candidate" });
        await expect(candidate).toContainText("is not a recommendation and is not validated");
        await expect(candidate.locator('[data-stored-evidence="funding"]')).toContainText("Nothing stored");
        await expect(candidate.locator('[data-stored-evidence="funding"]')).toContainText("No funding charge is calculated.");
        // P7.1: any exposed price resolution keeps the server's exact status/reasons and provenance.
        for (const reference of await page.locator("[data-price-resolution]").all()) {
          const status = await reference.getAttribute("data-price-resolution");
          expect(["AVAILABLE", "UNAVAILABLE"]).toContain(status);
          await expect(reference.locator("summary")).toContainText(
            `Public trade price used as a reference: ${status === "AVAILABLE" ? "available" : "not available"} (not a venue settlement price)`,
          );
          const resolution = JSON.parse((await reference.locator("pre").textContent()) ?? "{}");
          expect(resolution.status).toBe(status);
          if (status === "UNAVAILABLE") {
            expect(resolution.reasons.length).toBeGreaterThan(0);
            expect(resolution.mark).toBeNull();
          } else {
            expect(resolution.reasons).toEqual([]);
            expect(resolution.evidence.price_class).toBe("T4_PUBLIC_TRADE_NOT_VENUE_SETTLEMENT_MARK");
            expect(resolution.evidence.as_of_micros).toBeGreaterThanOrEqual(resolution.mark.knowable_at_micros);
            expect(resolution.selection_policy.policy_hash).toMatch(/^[a-f0-9]{64}$/);
          }
          for (const reason of resolution.reasons) await expect(reference).toContainText(reason);
        }
      }
    }

    // Candidates and paper: nothing is validated, and nothing on these pages can size or trade.
    await page.goto("/terminal?view=candidates");
    await expect(page.locator("#validation")).toContainText("Validated candidatesNone");
    await checkA11y();
    await page.goto("/terminal?view=paper");
    await expect(page.getByRole("region", { name: "Paper overview" })).toContainText("Latest signal");
    await expect(page.locator("main")).toContainText("Nothing is filled in for you.");
    await checkA11y();

    // Commands are gated by the same readiness: the paper test cannot be queued while OR-7/OR-11 are open.
    await page.goto("/terminal?view=commands");
    const console_ = page.getByRole("form", { name: "Terminal command console" });
    await expect(console_).toBeVisible();
    await console_.getByLabel("Command", { exact: true }).selectOption("PAPER_INCUBATION_START");
    await expect(console_.getByRole("button", { name: "Queue command" })).toBeDisabled();
    await expect(console_).toContainText("This command cannot start yet");
    await expect(console_.locator('[title*="BLOCKED_OWNER_DECISION_OR_7"]').first()).toBeVisible();

    const a11yResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/terminal reports a command connection failure without claiming an outcome or losing its retry identity", async ({ browser }) => {
    const context = await browser.newContext({ baseURL: dashboardUrl, extraHTTPHeaders: {} });
    const page = await context.newPage();
    const pageErrors: string[] = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));
    await page.goto("/login");
    await page.getByLabel("Operator Access Credential").fill(viewToken);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).toHaveURL(/\/dashboard/);
    await page.goto("/terminal?view=commands");
    const command = page.getByRole("form", { name: "Terminal command console" });
    // Intercept before submitting: this fixture never reaches a command authority or changes a runner.
    let release: () => void = () => {};
    const pending = new Promise<void>((resolve) => { release = resolve; });
    const submitted: unknown[] = [];
    await page.route("**/api/terminal/commands", async (route) => {
      submitted.push(route.request().postDataJSON());
      if (submitted.length === 1) {
        await pending;
        await route.abort("connectionfailed");
      } else {
        await route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
      }
    });
    const started = "11111111-2222-4333-8444-555555555555";
    const startCommand = command.getByLabel("Command that started it");
    // A change is usable only once hydration has installed the interactive handlers.
    await expect(async () => {
      await command.getByLabel("Command", { exact: true }).selectOption("RESEARCH_WATCH_STOP");
      await expect(startCommand).toBeVisible({ timeout: 500 });
    }).toPass({ timeout: 10_000 });
    // A required value is asked for, never sent empty.
    await command.getByRole("button", { name: "Queue command", exact: true }).click();
    expect(submitted).toEqual([]);
    await startCommand.fill(started);
    await command.getByText("Request key", { exact: true }).first().click();
    const requestKey = command.getByRole("textbox", { name: "Request key" });
    const key = await requestKey.inputValue();
    await command.getByRole("button", { name: "Queue command", exact: true }).focus();
    await page.keyboard.press("Enter");
    try {
      await expect(command.getByRole("button", { name: "Submitting…", exact: true })).toBeDisabled();
      await expect(command.getByLabel("Command", { exact: true })).toBeDisabled();
      await expect(startCommand).toBeDisabled();
      await expect(requestKey).toBeDisabled();
    } finally { release(); }
    await expect(command.locator('[aria-live="polite"]')).toContainText("The outcome is unknown: the connection failed");
    await expect(command).toContainText("Check the recent commands before you try again");
    await expect(command.getByRole("button", { name: "Queue command", exact: true })).toBeEnabled();
    await expect(requestKey).toHaveValue(key);
    expect(submitted).toEqual([{ kind: "RESEARCH_WATCH_STOP", inputs: { start_command_id: started }, idempotency_key: key }]);
    await command.getByRole("button", { name: "Queue command", exact: true }).click();
    await expect(command.locator('[aria-live="polite"]')).toContainText("the answer was incomplete");
    await expect(command).not.toContainText("Command undefined");
    await expect(requestKey).toHaveValue(key);
    expect(submitted[1]).toEqual(submitted[0]);
    expect(pageErrors).toEqual([]);
    await context.close();
  });

  test("/instruments workstation supports filtering, search, and deep interactive inspector", async ({
    browser,
  }) => {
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

    await page.goto("/instruments");
    await expect(page).toHaveURL(/\/instruments/);
    await expect(page.getByRole("heading", { name: "Instruments", level: 1 })).toBeVisible();

    const filters = page.getByRole("form", { name: "Instrument filters" });
    await expect(filters.getByLabel("Search instruments")).toBeVisible();
    // Only types and states the instrument master stores are offered.
    await expect(filters.getByLabel("Type").locator("option")).toHaveText(["All types", "Stocks", "ETFs", "Crypto", "Currencies", "Commodities"]);
    await expect(filters.getByLabel("Status").locator("option")).toHaveText(["All", "Active", "Delisted"]);

    const list = page.getByRole("region", { name: "On file" });
    await expect(list.getByRole("link").first()).toBeVisible();
    await expect(list.locator('[aria-current="true"]')).toHaveCount(1);
    await expect(page.getByRole("article", { name: "Instrument details" })).toBeVisible();

    await filters.getByLabel("Search instruments").fill("DEMO_EQ_B");
    await filters.getByRole("button", { name: "Apply" }).click();
    await expect(page).toHaveURL(/query=DEMO_EQ_B/);
    await expect(page.getByRole("article", { name: "Instrument details" }).getByRole("heading", { level: 2 })).toHaveText("DEMO_EQ_B");
    await expect(page.getByRole("link", { name: "Company fundamentals" })).toHaveAttribute("href", /fundamentals$/);

    // Verify zero live trading / execution controls
    await expect(page.getByRole("button", { name: /execute|trade|buy|sell/i })).toHaveCount(0);

    // Accessibility scan
    const a11yResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/data-health quality center enforces non-bypassable gates, findings breakdown, and passes a11y", async ({
    browser,
  }) => {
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

    await page.goto("/data-health");
    await expect(page).toHaveURL(/\/data-health/);
    await expect(page.getByRole("heading", { name: "Data quality", level: 1 })).toBeVisible();

    await expect(page.getByText("Data that fails a stopping check cannot be used until it is repaired.")).toBeVisible();
    await expect(page.getByText("No check can be switched off here.")).toBeVisible();

    const summary = page.getByRole("region", { name: "Summary" });
    await expect(summary).toContainText("Checks recorded");
    await expect(summary).toContainText("Checks that stop the data");

    // The filters offer only what the server records; the totals still describe every check.
    const filters = page.getByRole("form", { name: "Filter checks" });
    const total = await summary.innerText();
    await expect(filters.getByLabel("Applies to").locator("option")).toHaveText(["Anything", "One instrument", "One strategy", "An asset class", "Everything"]);
    await filters.getByLabel("Result").selectOption("true");
    await filters.getByRole("button", { name: "Apply" }).click();
    await expect(page).toHaveURL(/blocking=true/);
    expect((await summary.innerText()).split("Newest check")[0]).toBe(total.split("Newest check")[0]);

    // A check that does not exist is reported, never swapped for another one.
    await page.goto("/data-health?check=00000000-0000-4000-8000-000000000000");
    await expect(page.getByRole("main")).toContainText("This check could not be read");
    await expect(page.getByRole("article", { name: "Selected check" })).toHaveCount(0);
    await page.goto("/data-health");

    // Verify no bypass button exists anywhere on page
    const bypassButtons = page.getByRole("button", { name: /bypass|override|ignore/i });
    await expect(bypassButtons).toHaveCount(0);

    // Accessibility scan
    const a11yResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });

  test("/features workspace displays Level 1 catalog, Level 2 PIT materializations, and passes a11y", async ({
    browser,
  }) => {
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

    await page.goto("/features");
    await expect(page).toHaveURL(/\/features/);
    await expect(page.getByRole("heading", { name: "Features", level: 1 })).toBeVisible();

    const list = page.getByRole("region", { name: "Features", exact: true });
    await expect(list.getByRole("link").first()).toBeVisible();
    const record = page.getByRole("article", { name: "Selected feature" });
    await expect(record.getByRole("heading", { name: "Values" })).toBeVisible();
    await expect(record.getByRole("heading", { name: "How it is calculated" })).toBeVisible();

    // Before anything was known there is no value, and none is filled in.
    const scope = record.getByRole("form", { name: "Choose values" });
    await scope.getByLabel("Instrument").fill("DEMO");
    await scope.getByLabel("Data version").fill("demo");
    await scope.getByLabel("Known by (UTC)").fill("2001-01-01T00:00:01");
    await scope.getByRole("button", { name: "Show values" }).click();
    await expect(record).toContainText("No value was known by then");
    await expect(record.getByRole("table")).toHaveCount(0);

    // A feature that does not exist is reported, never swapped for another one.
    await page.goto("/features?feature_id=00000000-0000-4000-8000-000000000000");
    await expect(page.getByRole("main")).toContainText("This feature could not be read");
    await expect(record).toHaveCount(0);
    await page.goto("/features");

    // Verify zero live trading / execution controls
    await expect(page.getByRole("button", { name: /execute|trade|buy|sell/i })).toHaveCount(0);

    // Accessibility scan
    const a11yResults = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(a11yResults.violations).toEqual([]);
    expect(consoleErrors).toEqual([]);
    await context.close();
  });
});
