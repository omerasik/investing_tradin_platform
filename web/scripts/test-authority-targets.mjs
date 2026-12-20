import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { allowedAuthorityTarget } from "../app/authority-targets.ts";

const uuid = "00000000-0000-0000-0000-000000000001";
for (const symbol of ['BTCUSDT', 'ETHUSDT', 'SOLUSDT']) {
  assert.equal(allowedAuthorityTarget(`/operator-dashboard/research-terminal/signals?limit=50&symbol=${symbol}`), true);
}

// Every target lib/data-access.ts requests, built the way it builds them. A target
// the proxy refuses renders as UNAVAILABLE, which reads like "no evidence exists".
const requested = [
  "/operator-dashboard/workspace-references",
  "/operator-dashboard/evidence-catalog",
  "/operator-dashboard/capture-availability",
  "/operator-dashboard/chart-series",
  `/operator-dashboard/chart-series/${"a".repeat(64)}?max_points=400&instrument=${encodeURIComponent("CRYPTO:BYBIT:BTCUSDT:PERP")}`,
  `/operator-dashboard/chart-series/${"a".repeat(64)}/candles?timeframe=1h&limit=2000&end=${encodeURIComponent("2026-08-01T00:00:00Z")}`,
  "/operator-dashboard/instruments?limit=20&offset=0&query=BTC&asset_class=CRYPTO&lifecycle_status=ACTIVE",
  `/operator-dashboard/instruments/${encodeURIComponent("CRYPTO:BYBIT:BTCUSDT:PERP")}`,
  `/operator-dashboard/instruments/${encodeURIComponent("DEMO:XNAS:DEMO_EQ_A")}`,
  "/operator-dashboard/historical-datasets?limit=50&offset=0",
  "/operator-dashboard/data-health/assessments?limit=50&offset=0&scope_type=GLOBAL&blocking=true",
  `/operator-dashboard/data-health/assessments/${uuid}`,
  "/operator-dashboard/feature-definitions?limit=50&offset=0&family=PRICE_RETURNS",
  `/operator-dashboard/feature-definitions/${uuid}`,
  `/operator-dashboard/feature-materializations?feature_id=${uuid}&instrument=x&dataset_version=v&decision_time=2026-01-01T00%3A00%3A00Z`,
  "/operator-dashboard/signals?as_of=2026-01-01T00%3A00%3A00Z&limit=20",
  "/operator-dashboard/risk-decisions?limit=20&offset=0",
  "/operator-dashboard/strategies?limit=20&offset=0",
  "/operator-dashboard/experiments?limit=20&offset=0",
  `/operator-dashboard/experiments/${uuid}`,
  `/operator-dashboard/experiments/${uuid}/trade-ledger?limit=25&offset=0&order=asc&direction=LONG&status=CLOSED&q=3`,
  `/operator-dashboard/experiments/${uuid}/trade-ledger?trade_index=4&limit=1`,
  `/operator-dashboard/experiments/${uuid}/equity-drawdown?limit=1000&offset=1000`,
  `/operator-dashboard/experiments/${uuid}/performance`,
  `/operator-dashboard/fundamentals/${encodeURIComponent("US:XNAS:AAPL")}`,
  `/operator-dashboard/fundamentals/${encodeURIComponent("US:XNAS:AAPL")}?as_of=2026-06-01T23%3A59%3A59Z`,
  `/operator-dashboard/experiments/${uuid}/performance?window_length=30&periods_per_year=365&risk_free_per_period=0.0001`,
  `/operator-dashboard/strategy-scorecards/${uuid}`,
  "/operator-dashboard/strategy-scorecards?limit=20",
  "/operator-dashboard/regime-runs?limit=20",
  `/operator-dashboard/regime-runs/${uuid}`,
  "/operator-dashboard/portfolio-construction-runs?limit=20",
  `/operator-dashboard/portfolio-construction-runs/${uuid}`,
  "/operator-dashboard/investment-theses?limit=20",
  "/operator-dashboard/investment-portfolios?limit=20",
  "/operator-dashboard/news-events?limit=20",
  `/operator-dashboard/paper-orders/${uuid}`,
  "/operator-dashboard/paper-orders?limit=20",
  "/operator-dashboard/paper-accounts/demo-paper/reconciliation",
  "/operator-dashboard/audit-events?limit=20",
  `/operator-dashboard/audit-events/${uuid}`,
  "/operator-dashboard/sre-overview",
  "/operator-dashboard/strategy-lab/studies?limit=50",
  "/operator-dashboard/strategy-lab/studies?limit=25&offset=0&strategy_family=trend_ma_cross&instrument=ETHUSDT",
  `/operator-dashboard/strategy-lab/studies/${uuid}`,
  `/operator-dashboard/strategy-lab/studies/${uuid}/trials?limit=25&offset=50&sort=total_return&direction=desc&outcome=EVALUATED&frozen_only=true`,
  `/operator-dashboard/strategy-lab/studies/${uuid}/trials/${uuid}`,
  `/operator-dashboard/strategy-lab/studies/${uuid}/heatmap`,
  `/operator-dashboard/strategy-lab/studies/${uuid}/heatmap?x=fast_bars&y=slow_bars&metric=total_return&fixed=band%3A0.0005&fixed=direction%3Along_only`,
  `/operator-dashboard/strategy-lab/studies/${uuid}/break-even-distribution`,
  "/operator-dashboard/opportunity-review?limit=50",
  "/operator-dashboard/pit-evidence-coverage",
  "/operator-dashboard/pit-evidence-coverage?limit=50",
  "/operator-dashboard/pit-evidence-coverage?limit=50&stale_after_hours=24",
  "/operator-dashboard/research-campaign-summary",
  "/operator-dashboard/research-campaign-summary?limit=20",
  `/operator-dashboard/strategy-lab/studies/${uuid}/robustness`,
  `/operator-dashboard/strategy-lab/studies/${uuid}/robustness?metric=break_even_cost_bps`,
  "/operator-dashboard/research-terminal/overview",
  "/operator-dashboard/research-terminal/reruns?limit=50",
  "/operator-dashboard/research-terminal/validation?limit=200",
  "/operator-dashboard/research-terminal/signals?limit=50",
  "/operator-dashboard/research-terminal/accounts",
  "/operator-dashboard/research-terminal/incubation",
  "/operator-dashboard/research-terminal/activation",
  "/operator-dashboard/research-terminal/commands?limit=30",
  "/operator-dashboard/research-terminal/paper-account?account_id=owner-paper",
  "/operator-dashboard/research-terminal/walk-forward?limit=50",
  `/operator-dashboard/research-terminal/walk-forward?limit=20&study_id=${uuid}`,
  `/operator-dashboard/research-terminal/walk-forward/${"a".repeat(64)}`,
  "/operator-dashboard/research-terminal/candidates?limit=50",
  `/operator-dashboard/research-terminal/candidates/${uuid}/${uuid}`,
  `/operator-dashboard/research-terminal/candidates/${uuid}/${uuid}/paper-evidence`,
  `/operator-dashboard/research-terminal/compare?study_id=${uuid}`,
  `/operator-dashboard/research-terminal/compare?study_id=${uuid}&study_id=${uuid}&sort_dimension=SEARCH&sort_metric=total_return&sort_direction=DESC`,
];
for (const target of requested) {
  assert.equal(allowedAuthorityTarget(target), true, `refused: ${target}`);
}

// Every path data-access.ts names is covered by the list above.
const source = readFileSync(new URL("../app/lib/data-access.ts", import.meta.url), "utf8");
const named = [...source.matchAll(/authorityUrl\((?:ctx\.)?origin, [`"](\/operator-dashboard\/[a-z/-]+)/g)].map((m) => m[1]);
assert.ok(named.length > 20, "data-access targets were found");
for (const path of named) {
  assert.ok(
    requested.some((target) => target.startsWith(path)),
    `data-access.ts requests ${path} but this test does not prove the proxy allows it`,
  );
}

const refused = [
  `/operator-dashboard/experiments/${uuid}?x=1`,
  `/operator-dashboard/experiments/${uuid}/trade-ledger?path=..`,
  `/operator-dashboard/experiments/${uuid}/trade-ledger?score=1`,
  `/operator-dashboard/experiments/${uuid}/equity-drawdown?order=desc`,
  `/operator-dashboard/experiments/${uuid}/equity-drawdown/extra`,
  `/operator-dashboard/experiments/${uuid}/performance?benchmark=SPY`,
  `/operator-dashboard/fundamentals/${encodeURIComponent("US:XNAS:AAPL")}?limit=5`,
  "/operator-dashboard/fundamentals/..",
  "/operator-dashboard/fundamentals/a%2Fb",
  `/operator-dashboard/experiments/${uuid}/performance?limit=5`,
  `/operator-dashboard/experiments/${uuid}/performance/extra`,
  "/operator-dashboard/experiments/not-a-uuid/trade-ledger",
  `/operator-dashboard/experiments/${uuid}/../trade-ledger`,
  "https://evil.example/operator-dashboard/sre-overview",
  "/operator-dashboard/evidence-catalog?limit=5",
  "/operator-dashboard/historical-datasets?dsn=x",
  "/operator-dashboard/instruments/..%2F..%2Fhealth",
  "/operator-dashboard/instruments/a%2Fb",
  "/operator-dashboard/instruments/..",
  "/operator-dashboard/signals?limit=5",
  "/operator-dashboard/chart-series?limit=5",
  `/operator-dashboard/chart-series/${"A".repeat(64)}`,
  `/operator-dashboard/chart-series/${"a".repeat(63)}`,
  `/operator-dashboard/chart-series/${"a".repeat(64)}?path=..`,
  `/operator-dashboard/chart-series/${"a".repeat(64)}/candles`,
  `/operator-dashboard/chart-series/${"a".repeat(64)}/candles?timeframe=1h&path=..`,
  `/operator-dashboard/chart-series/${"a".repeat(63)}/candles?timeframe=1h`,
  "/research/backtests",
  "/paper-oms/orders/x",
  `/operator-dashboard/paper-orders/${uuid}?x=1`,
  "/operator-dashboard/research-terminal/overview?limit=5",
  "/operator-dashboard/research-terminal/signals?symbol=BTCUSDT&authority=INCUBATING",
  "/operator-dashboard/research-terminal/holdout",
  "/operator-dashboard/research-terminal/walk-forward?symbol=BTCUSDT",
  `/operator-dashboard/research-terminal/walk-forward/${"A".repeat(64)}`,
  `/operator-dashboard/research-terminal/walk-forward/${"a".repeat(64)}?limit=1`,
  `/operator-dashboard/research-terminal/candidates/${uuid}`,
  `/operator-dashboard/research-terminal/candidates/${uuid}/${uuid}?x=1`,
  `/operator-dashboard/research-terminal/candidates/${uuid}/../${uuid}`,
  `/operator-dashboard/research-terminal/candidates/${uuid}/${uuid}/paper-evidence?x=1`,
  `/operator-dashboard/research-terminal/candidates/${uuid}/paper-evidence`,
  "/operator-dashboard/research-terminal/compare",
  `/operator-dashboard/research-terminal/compare?sort_metric=total_return`,
  `/operator-dashboard/research-terminal/compare?study_id=${uuid}&candidate_set_hash=${"a".repeat(64)}`,
  `/operator-dashboard/research-terminal/compare?study_id=${uuid}&score=composite`,
  `/operator-dashboard/strategy-lab/studies/${uuid}?x=1`,
  "/operator-dashboard/strategy-lab/studies/ABCDEF01-0000-0000-0000-000000000001",
  `/operator-dashboard/strategy-lab/studies/${uuid}/trials?path=..`,
  `/operator-dashboard/strategy-lab/studies/${uuid}/trials/${uuid}?sort=x`,
  `/operator-dashboard/strategy-lab/studies/${uuid}/trials/../reruns`,
  "/operator-dashboard/strategy-lab/studies?dsn=x",
  "/operator-dashboard/pit-evidence-coverage?dsn=x",
  "/operator-dashboard/pit-evidence-coverage?stale_after_hours=24&as_of=2026-01-01",
  "/operator-dashboard/pit-evidence-coverage/extra",
  "/operator-dashboard/research-campaign-summary?study_id=x",
  "/operator-dashboard/research-campaign-summary/../watchlist",
  "/operator-dashboard/watchlist",
  `/operator-dashboard/strategy-lab/studies/${uuid}/heatmap?best=1`,
  `/operator-dashboard/strategy-lab/studies/${uuid}/break-even-distribution?limit=10`,
  `/operator-dashboard/strategy-lab/studies/${uuid}/robustness?dsn=x`,
  `/operator-dashboard/strategy-lab/studies/${uuid}/robustness/../reruns`,
  `/operator-dashboard/strategy-lab/studies/${uuid}/heatmap/../reruns`,
];
for (const target of refused) {
  assert.equal(allowedAuthorityTarget(target), false, `allowed: ${target}`);
}

console.log(`authority target allowlist: ${requested.length} allowed, ${refused.length} refused`);
