import { defineConfig } from "@playwright/test";

// Personal portfolio and its performance, watch list, price alerts, trade planner, trade journal, valuation, strategy builder and strategy search workflows against the REAL stack: FastAPI dev app over a disposable, migrated PostgreSQL
// (POSTGRES_DSN) plus the Next.js server. CI runs it in the core shard (.github/workflows/verify.yml).
const viewToken = "portfolio-e2e-view-token"; // pragma: allowlist secret
const api = process.env.PORTFOLIO_E2E_API_PORT ?? "8792";

export default defineConfig({
  testDir: "./e2e",
  testMatch: /(personal-portfolio|portfolio-performance|personal-watchlist|price-alerts|trade-planner|challenge-odds|drawdown-odds|liquidation-price|saved-screens|trade-journal|idea-log|valuation|strategy-builder|strategy-searches|strategy-watch|market-strategies|evaluation-rules|forward-tracking|auto-search|research-results|campaigns)\.spec\.ts/,
  timeout: 60_000,
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:3003",
    trace: "off",
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : undefined,
  },
  webServer: [
    {
      command: "python e2e/support/personal_portfolio_stack.py",
      url: `http://127.0.0.1:${api}/health/live`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: { POSTGRES_DSN: process.env.POSTGRES_DSN ?? "", TRADE_PLATFORM_OPERATOR_TOKEN: "portfolio-e2e-operator-token", API_PORT: api }, // pragma: allowlist secret
    },
    {
      command: process.env.PORTFOLIO_E2E_NEXT_COMMAND ?? "npx next start -p 3003",
      url: "http://127.0.0.1:3003/login",
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        TRADE_PLATFORM_DASHBOARD_CONFIG_PATH: "e2e/support/portfolio-e2e.dashboard.config.json",
        TRADE_PLATFORM_OPERATOR_TOKEN: "portfolio-e2e-operator-token", // pragma: allowlist secret
        TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN: viewToken,
        TRADE_PLATFORM_SESSION_SECRET: "portfolio-e2e-session-secret", // pragma: allowlist secret
      },
    },
  ],
});
