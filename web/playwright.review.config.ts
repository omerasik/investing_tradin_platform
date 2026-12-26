import { defineConfig } from "@playwright/test";

// Evidence-review pages (/opportunities, /pit-coverage, /campaign-summary, /watchlist) against a
// deterministic stub of the protected API; see e2e/support/review-stub-api.ts. Own port so it never
// collides with the PostgreSQL-backed suites.
const viewToken = "review-stub-view-token"; // pragma: allowlist secret

export default defineConfig({
  testDir: "./e2e",
  testMatch: /(evidence-review|trade-explorer|performance-analytics|fundamentals-workspace|research-screener|investment-opportunities|chart-indicators|chart-replay|chart-drawings|chart-layout|language)\.spec\.ts/,
  timeout: 30_000,
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:3002",
    trace: process.env.PLAYWRIGHT_TRACE === "off" ? "off" : "retain-on-failure",
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : undefined,
  },
  webServer: {
    command: "npx next start -p 3002",
    url: "http://127.0.0.1:3002/login",
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      TRADE_PLATFORM_DASHBOARD_CONFIG_PATH: "e2e/support/review-stub.dashboard.config.json",
      TRADE_PLATFORM_OPERATOR_TOKEN: "review-stub-operator-token", // pragma: allowlist secret
      TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN: viewToken,
      TRADE_PLATFORM_SESSION_SECRET: "review-stub-session-secret", // pragma: allowlist secret
    },
  },
});
