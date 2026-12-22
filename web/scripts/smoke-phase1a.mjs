/** Browser acceptance for the isolated Phase 1A synthetic fixture. Starts no services. */
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium, expect } from "@playwright/test";

const timeout = 20_000;
const absentSeries = "f".repeat(64);
const absentStudy = "00000000-0000-4000-8000-000000000001";
const authorities = (path) => "/api/authorities?target=" + encodeURIComponent("/operator-dashboard" + path);

function required(name) {
  const value = process.env[name];
  assert.ok(value, `${name} is required`);
  return value;
}

function loopback(value) {
  const url = new URL(value);
  assert.ok(url.protocol === "http:" && url.hostname === "127.0.0.1" &&
    url.pathname === "/" && !url.search && !url.hash && !url.username && !url.password,
    "Phase 1A acceptance only runs against loopback HTTP services");
  return url.origin;
}

async function acceptance() {
  const dashboard = loopback(required("DASHBOARD_URL"));
  const api = loopback(process.env.API_URL ?? required("TRADE_PLATFORM_API_BASE_URL"));
  const identity = JSON.parse(await readFile(required("PHASE1A_RECEIPT"), "utf8")).identity;
  const { dataset_id: dataset, study_id: study, chart_manifest_hash: series } = identity;
  const studyPath = `/strategy-lab/studies/${study}`;
  const chartPath = "/chart-series";
  assert.notEqual(series, absentSeries);
  assert.notEqual(study, absentStudy);
  const started = Date.now();

  const readyResponse = await fetch(api + "/health/lite-ready", { signal: AbortSignal.timeout(timeout) });
  assert.equal(readyResponse.status, 200);
  const ready = await readyResponse.json();
  assert.equal(ready.data_origin, "SYNTHETIC");
  assert.equal(ready.dataset_id, dataset);
  assert.equal(ready.live_trading_enabled, false);
  assert.equal(ready.paper_execution_enabled, false);
  assert.equal(ready.research_commands_enabled, false);
  for (const path of [chartPath, studyPath]) {
    const response = await fetch(api + "/operator-dashboard" + path, { signal: AbortSignal.timeout(timeout) });
    assert.equal(response.status, 401, `backend rejects unauthenticated ${path}`);
  }
  const reader = { Authorization: `Bearer ${required("TRADE_PLATFORM_OPERATOR_TOKEN")}` };
  const directChart = await fetch(api + "/operator-dashboard" + chartPath, {
    headers: reader, signal: AbortSignal.timeout(timeout),
  });
  assert.equal(directChart.status, 200);
  assert.equal(directChart.headers.get("X-Trade-Platform-Data-Origin"), "SYNTHETIC");
  assert.deepEqual((await directChart.json()).items.map(item => item.dataset_version_id), [dataset]);
  const command = JSON.stringify({ kind: "STRATEGY_SEARCH", inputs: {}, idempotency_key: "phase1a-refused" });
  const directRefusal = await fetch(api + "/operator-dashboard/research-terminal/commands", {
    method: "POST", headers: { ...reader, "Content-Type": "application/json" },
    body: command, signal: AbortSignal.timeout(timeout),
  });
  assert.equal(directRefusal.status, 403);
  assert.equal((await directRefusal.json()).detail, "LITE_READ_ONLY");

  const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE });
  try {
    const context = await browser.newContext({ baseURL: dashboard });
    const page = await context.newPage();
    page.setDefaultTimeout(timeout);
    page.setDefaultNavigationTimeout(timeout);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    const syntheticNotice = page.getByRole("status", { name: "Synthetic research terminal limits" });
    async function read(path) {
      const response = await page.request.get(authorities(path));
      assert.equal(response.status(), 200, path);
      return response.json();
    }

    for (const path of [chartPath, studyPath]) {
      assert.equal((await page.request.get(authorities(path))).status(), 401);
    }
    await page.goto("/terminal?symbol=BTCUSDT");
    await page.waitForURL(/\/login/);
    await page.getByLabel("Operator Access Credential").fill(required("TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN"));
    await page.getByRole("button", { name: "Sign In" }).click();
    await page.waitForURL(url => url.pathname !== "/login");
    const cookie = (await context.cookies()).find(item => item.name === "dashboard_session");
    assert.ok(cookie?.httpOnly && cookie.sameSite === "Lax", "authenticated session cookie");

    await page.goto("/terminal?symbol=BTCUSDT");
    await expect(syntheticNotice).toContainText("SYNTHETIC DATA");
    await expect(page.getByRole("region", { name: "Strategy Lab studies" })
      .getByRole("link", { name: "Synthetic BTCUSDT breakout fixture" })).toHaveAttribute("href", new RegExp(`study=${study}`));

    await page.getByRole("link", { name: "Market Chart for BTCUSDT" }).click();
    await page.waitForURL(url => url.pathname === "/chart" && url.searchParams.get("series") === series);
    await expect(syntheticNotice).toContainText("SYNTHETIC DATA");
    const chart = page.getByRole("article", { name: "Market Chart", exact: true });
    await expect(chart.getByRole("img", { name: /BTCUSDT.*synthetic fixture/ }).locator("canvas").first()).toBeVisible();
    await expect(chart).toContainText("The chart never updates on its own.");
    await chart.getByText("Authority Provenance & Verification").click();
    await expect(chart.getByText(dataset, { exact: true })).toBeVisible();
    await expect(chart).not.toContainText("Bybit public trade archive");
    const catalogue = await read(chartPath);
    assert.deepEqual(catalogue.items.map(item => item.dataset_version_id), [dataset]);
    assert.equal(catalogue.items[0].manifest_hash, series);
    assert.equal(catalogue.items[0].row_count, 2_880);
    const candleRead = await read(`${chartPath}/${series}/candles?timeframe=1h&limit=48`);
    assert.equal(candleRead.series.dataset_version_id, dataset);
    assert.equal(candleRead.coverage.source_bars, 2_880);
    assert.equal(candleRead.coverage.missing_source_bars, 0);
    assert.equal(candleRead.candles.length, 48);

    await chart.getByRole("link", { name: "Strategy Lab studies on BTCUSDT" }).click();
    await page.waitForURL(url => url.pathname === "/strategy-lab");
    await expect(syntheticNotice).toContainText("SYNTHETIC DATA");
    const studyPanel = page.getByRole("article", { name: "Study", exact: true });
    await expect(studyPanel.getByRole("heading", { name: /Synthetic BTCUSDT breakout fixture/ })).toBeVisible();
    await studyPanel.getByText("Authority Provenance & Verification").click();
    await expect(studyPanel.getByText(dataset, { exact: false }).first()).toBeVisible();
    await expect(studyPanel.getByRole("link", { name: "See these bars on the chart" }))
      .toHaveAttribute("href", new RegExp(`series=${series}`));
    const economics = studyPanel.getByRole("region", { name: "Economics", exact: true });
    await expect(economics.locator('[data-economics="verified"]')).toContainText("Not available");
    await expect(economics.locator('[data-economics="net"]')).toContainText("Not available");

    const detail = await read(studyPath);
    assert.equal(detail.summary.study_id, study);
    assert.deepEqual(detail.summary.datasets.map(binding => binding.dataset_version_id), [dataset]);
    assert.equal(detail.summary.datasets[0].content_hash, catalogue.items[0].window.content_hash);
    assert.equal(detail.summary.authority.promotable, false);
    assert.equal(detail.summary.result_count, identity.trial_count);
    assert.equal(detail.summary.planned_trial_count, identity.trial_count);
    assert.equal(detail.manifests.at(-1).manifest_hash, identity.study_manifest_hash);
    assert.deepEqual(detail.manifests.at(-1).outcomes, identity.outcomes);
    const trials = await read(`${studyPath}/trials?limit=100`);
    assert.equal(trials.total, identity.trial_count);
    assert.equal(trials.items.length, trials.total);
    assert.deepEqual(
      Object.fromEntries(trials.items.map(trial => [trial.trial_id, trial.result_content_hash])),
      identity.result_hashes,
    );
    const evaluated = trials.items.find(trial => trial.outcome === "EVALUATED");
    assert.ok(evaluated && typeof evaluated.metrics.total_return === "string");
    await studyPanel.getByRole("link", { name: "Variants", exact: true }).click();
    await page.getByRole("region", { name: "Variant results", exact: true })
      .getByRole("link", { name: String(evaluated.ordinal), exact: true }).click();
    const trialPanel = page.getByRole("article", { name: "Variant details", exact: true });
    await trialPanel.getByText("Identities", { exact: true }).click();
    await expect(trialPanel.getByText(evaluated.result_content_hash, { exact: true })).toBeVisible();
    await expect(trialPanel.getByRole("region", { name: "Search metrics" })
      .getByText(evaluated.metrics.total_return, { exact: true }).first()).toBeVisible();

    await page.goto(`/chart?symbol=BTCUSDT&series=${absentSeries}`);
    await expect(chart).toContainText("No exact historical catalogue association");
    await expect(chart.locator("canvas")).toHaveCount(0);
    await page.goto(`/strategy-lab?study=${absentStudy}`);
    await expect(studyPanel).toContainText("EMPTY: No durable evidence matched this configured reference.");
    await expect(studyPanel.getByText(dataset, { exact: false })).toHaveCount(0);

    const refused = await page.evaluate(async body => {
      const response = await fetch("/api/terminal/commands", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body,
      });
      return { status: response.status, text: await response.text() };
    }, command);
    assert.equal(refused.status, 403);
    assert.match(refused.text, /LITE_READ_ONLY/);
    await page.getByRole("button", { name: "Sign Out" }).click();
    await page.waitForURL(/\/login/);
    assert.ok(!(await context.cookies()).some(item => item.name === "dashboard_session"));
    assert.deepEqual(errors, [], "browser errors");
    console.log(JSON.stringify({ status: "PASS", dataset_id: dataset, study_id: study, trials: trials.total,
      candles: candleRead.candles.length, duration_ms: Date.now() - started }));
  } finally {
    await browser.close();
  }
}

acceptance().catch(error => {
  console.error(error.stack);
  process.exitCode = 1;
});
