/** Browser contract for a bounded archive replay. Starts no services and downloads no data. */
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium, expect } from "@playwright/test";

const timeout = 20_000;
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
    "Phase 1B acceptance only runs against loopback HTTP services");
  return url.origin;
}

async function acceptance() {
  const dashboard = loopback(required("DASHBOARD_URL"));
  const api = loopback(required("TRADE_PLATFORM_API_BASE_URL"));
  const receipt = JSON.parse(await readFile(required("PHASE1B_RECEIPT"), "utf8"));
  const { dataset_id: dataset, chart_manifest_hash: series, utc_day: day, symbol, data_origin: origin } = receipt;
  assert.match(dataset, /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/);
  assert.match(series, /^[0-9a-f]{64}$/);
  assert.equal(day, "2026-08-01");
  assert.equal(symbol, "BTCUSDT");
  assert.ok(["SYNTHETIC_PROBE", "BYBIT_PUBLIC_TRADE_ARCHIVE"].includes(origin));
  assert.equal(receipt.publication_lag, "UNSET_PENDING_OWNER_DECISION_OR_5");
  assert.equal(receipt.strategy_scoring_enabled, false);
  assert.equal(receipt.coverage.bars, 1440);
  assert.equal(receipt.coverage.missing_minutes, 0);
  const started = Date.now();

  const readyResponse = await fetch(api + "/health/lite-ready", { signal: AbortSignal.timeout(timeout) });
  assert.equal(readyResponse.status, 200);
  const ready = await readyResponse.json();
  assert.equal(ready.dataset_id, dataset);
  assert.equal(ready.data_origin, origin);
  assert.equal(ready.publication_lag, receipt.publication_lag);
  for (const key of ["strategy_scoring_enabled", "research_commands_enabled", "paper_execution_enabled", "live_trading_enabled"]) {
    assert.equal(ready[key], false, key);
  }
  const chartPath = "/chart-series";
  const reader = { Authorization: `Bearer ${required("TRADE_PLATFORM_OPERATOR_TOKEN")}` };
  const path = api + "/operator-dashboard" + chartPath;
  assert.equal((await fetch(path, { signal: AbortSignal.timeout(timeout) })).status, 401);
  const catalogue = await fetch(path, { headers: reader, signal: AbortSignal.timeout(timeout) });
  assert.equal(catalogue.status, 200);
  assert.equal(catalogue.headers.get("X-Trade-Platform-Data-Origin"), origin);
  const command = JSON.stringify({ kind: "STRATEGY_SEARCH", inputs: {}, idempotency_key: "phase1b-refused" });
  const denied = await fetch(api + "/operator-dashboard/research-terminal/commands", {
    method: "POST", headers: { ...reader, "Content-Type": "application/json" },
    body: command, signal: AbortSignal.timeout(timeout),
  });
  assert.equal(denied.status, 403);
  assert.equal((await denied.json()).detail, "LITE_READ_ONLY");

  const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE });
  try {
    const context = await browser.newContext({ baseURL: dashboard });
    const page = await context.newPage();
    page.setDefaultTimeout(timeout);
    page.setDefaultNavigationTimeout(timeout);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    const banner = page.getByRole("status", { name: "Archive replay limits" });
    const synthetic = origin === "SYNTHETIC_PROBE";
    const provenance = synthetic ? "SYNTHETIC PROBE" : "PUBLIC TRADE ARCHIVE";

    assert.equal((await page.request.get(authorities(chartPath))).status(), 401);
    await page.goto("/terminal?symbol=BTCUSDT");
    await page.waitForURL(/\/login/);
    await page.getByLabel("Operator Access Credential").fill(required("TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN"));
    await page.getByRole("button", { name: "Sign In" }).click();
    await page.waitForURL(url => url.pathname !== "/login");
    await page.goto("/terminal?symbol=BTCUSDT");
    await expect(banner).toContainText(provenance);
    await expect(banner).toContainText("Publication lag is unknown.");
    await expect(banner).toContainText("Strategy scoring, verified trading costs and net profitability are unavailable.");
    await page.goto("/terminal?view=commands");
    await expect(page.locator("main")).toContainText("This version is read only");
    await expect(page.getByRole("form", { name: "Terminal command console" })).toHaveCount(0);
    await page.goto("/terminal?symbol=BTCUSDT");

    await page.getByRole("link", { name: "BTCUSDT research chart" }).click();
    await page.waitForURL(url => url.pathname === "/chart" && url.searchParams.get("series") === series);
    const chart = page.getByRole("article", { name: "Market Chart", exact: true });
    await expect(chart.getByRole("img", { name: /BTCUSDT/ }).locator("canvas").first()).toBeVisible();
    await expect(chart).toContainText(synthetic ? "SYNTHETIC RESEARCH BARS" : "HISTORICAL RESEARCH BARS: NOT LIVE PRICES.");
    await expect(chart).toContainText("NO_TIMING_AUTHORITY");
    await expect(chart).toContainText("Publication lag is unknown.");
    await chart.getByText("Authority Provenance & Verification").click();
    await expect(chart.getByText(dataset, { exact: true })).toBeVisible();
    if (synthetic) await expect(chart).not.toContainText("Bybit public trade archive");
    else await expect(chart).toContainText("Bybit public trade archive");

    const chartRead = await page.request.get(authorities(`${chartPath}/${series}/candles?timeframe=1h&limit=24`));
    assert.equal(chartRead.status(), 200);
    const candles = await chartRead.json();
    assert.equal(candles.series.dataset_version_id, dataset);
    assert.equal(candles.series.manifest_hash, series);
    assert.equal(candles.series.tier_ceiling, "NO_TIMING_AUTHORITY");
    assert.equal(candles.series.window.first_utc_day, day);
    assert.equal(candles.series.window.last_utc_day, day);
    assert.equal(candles.series.window.content_hash, receipt.dataset_content_hash);
    assert.equal(candles.series.window.bar_logical_content_hash, receipt.bar_logical_content_hash);
    assert.equal(candles.coverage.source_bars, receipt.coverage.bars);
    assert.equal(candles.coverage.missing_source_bars, receipt.coverage.missing_minutes);
    const first = Date.parse(`${day}T00:00:00Z`);
    const hour = 3_600_000;
    assert.equal(candles.candles.length, 24);
    for (const [index, candle] of candles.candles.entries()) {
      assert.equal(Date.parse(candle.open_at), first + index * hour);
      assert.equal(Date.parse(candle.close_at), first + (index + 1) * hour);
      assert.equal(candle.bar_count, 60);
      assert.equal(candle.complete, true);
    }

    await chart.getByRole("link", { name: "Strategy Lab studies on BTCUSDT" }).click();
    await page.waitForURL(url => url.pathname === "/strategy-lab");
    await expect(banner).toContainText(provenance);
    await expect(page.getByRole("region", { name: "Studies", exact: true })).toContainText("No study matches these filters.");
    const studyList = await page.request.get(authorities("/strategy-lab/studies?instrument=BTCUSDT"));
    assert.equal(studyList.status(), 200);
    assert.deepEqual((await studyList.json()).items, []);
    const write = await page.evaluate(async body => {
      const response = await fetch("/api/terminal/commands", {
        method: "POST", headers: { "Content-Type": "application/json" }, body,
      });
      return response.status;
    }, command);
    assert.equal(write, 403);
    const absentSeries = "f".repeat(64);
    assert.notEqual(series, absentSeries);
    await page.goto(`/chart?symbol=BTCUSDT&series=${absentSeries}`);
    await expect(chart).toContainText("No exact price history");
    await expect(chart.locator("canvas")).toHaveCount(0);
    await page.getByRole("button", { name: "Sign Out" }).click();
    await page.waitForURL(/\/login/);
    assert.equal((await page.request.get(authorities(chartPath))).status(), 401);
    assert.deepEqual(errors, [], "browser errors");

    console.log(JSON.stringify({ status: "PASS", data_origin: origin, dataset_id: dataset, utc_day: day,
      candles: candles.candles.length, duration_ms: Date.now() - started, strategy_scoring_enabled: false }));
  } finally {
    await browser.close();
  }
}

acceptance().catch(error => {
  console.error(error.stack);
  process.exitCode = 1;
});
