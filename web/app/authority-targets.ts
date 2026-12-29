/**
 * The closed set of backend read targets the dashboard may proxy. GET-only, exact
 * paths, named query keys; anything else is refused before a token is attached.
 *
 * Every target `lib/data-access.ts` requests must be listed here -- a target the
 * proxy refuses renders as "UNAVAILABLE", which reads like "no evidence exists".
 */

const exactUuidPath = /^\/operator-dashboard\/(feature-definitions|experiments|strategy-scorecards|regime-runs|portfolio-construction-runs|audit-events|paper-orders|data-health\/assessments)\/[0-9a-fA-F-]{36}$/;
const paperAccountReconciliationPath = /^\/operator-dashboard\/paper-accounts\/[A-Za-z0-9:_-]+\/reconciliation$/;
// Canonical instrument ids contain ":" and arrive percent-encoded ("US%3AXNYS%3AC208").
// Only the ":" escape is accepted, and never "..", so no encoded "/" can reach the backend.
const instrumentDetailPath = /^\/operator-dashboard\/instruments\/(?:[A-Za-z0-9_-]|\.(?!\.)|:|%3[Aa]){1,240}$/;

const fundamentalsPath = /^\/operator-dashboard\/fundamentals\/(?:[A-Za-z0-9_-]|\.(?!\.)|:|%3[Aa]){1,240}$/;
const fundamentalsKeys = new Set(["as_of"]);

const personalPortfolioViewPath = /^\/personal-portfolios\/[0-9a-fA-F-]{36}(?:\/performance)?$/;
const personalPortfolioKeys = new Set(["query", "limit"]);

const chartSeriesPath = /^\/operator-dashboard\/chart-series\/[0-9a-f]{64}$/;
const chartCandlesPath = /^\/operator-dashboard\/chart-series\/[0-9a-f]{64}\/candles$/;
const chartIndicatorsPath = /^\/operator-dashboard\/chart-series\/[0-9a-f]{64}\/indicators$/;
const chartIndicatorsKeys = new Set(["timeframe", "indicator", "end", "limit"]);

const experimentUuid = "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}";
const tradeLedgerPath = new RegExp(`^/operator-dashboard/experiments/${experimentUuid}/trade-ledger$`);
const tradeLedgerKeys = new Set(["limit", "offset", "direction", "status", "q", "trade_index", "order"]);
const equityDrawdownPath = new RegExp(`^/operator-dashboard/experiments/${experimentUuid}/equity-drawdown$`);
const equityDrawdownKeys = new Set(["limit", "offset"]);
const performancePath = new RegExp(`^/operator-dashboard/experiments/${experimentUuid}/performance$`);
const performanceKeys = new Set(["window_length", "periods_per_year", "risk_free_per_period"]);

const studyUuid = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}";
const studyDetailPath = new RegExp(`^/operator-dashboard/strategy-lab/studies/${studyUuid}$`);
const studyTrialPath = new RegExp(`^/operator-dashboard/strategy-lab/studies/${studyUuid}/trials/${studyUuid}$`);
const studyTrialsPath = new RegExp(`^/operator-dashboard/strategy-lab/studies/${studyUuid}/trials$`);
const studyTrialsKeys = new Set(["limit", "offset", "sort", "direction", "outcome", "frozen_only"]);
const studyHeatmapPath = new RegExp(`^/operator-dashboard/strategy-lab/studies/${studyUuid}/heatmap$`);
const studyHeatmapKeys = new Set(["x", "y", "metric", "fixed"]);
const studyBreakEvenPath = new RegExp(`^/operator-dashboard/strategy-lab/studies/${studyUuid}/break-even-distribution$`);
const studyRobustnessPath = new RegExp(`^/operator-dashboard/strategy-lab/studies/${studyUuid}/robustness$`);
const studyRobustnessKeys = new Set(["metric"]);
const personalIdeaPath = new RegExp(`^/personal-ideas/${studyUuid}$`);
const strategySearchPath = /^\/strategy-searches\/[0-9a-f]{64}$/;
const strategySearchKeys = new Set(["reason", "limit", "offset"]);
const researchResultPath = /^\/research-results\/[0-9a-f]{64}$/;
const researchCampaignPath = /^\/research-campaigns\/[0-9a-f]{64}$/;
const strategyLogPath = new RegExp(`^/strategy-log/${studyUuid}$`);
const personalJournalTradePath = new RegExp(`^/personal-trade-journal/${studyUuid}$`);
const terminalWalkForwardPath = /^\/operator-dashboard\/research-terminal\/walk-forward\/[0-9a-f]{64}$/;
const terminalCandidatePath = new RegExp(`^/operator-dashboard/research-terminal/candidates/${studyUuid}/${studyUuid}$`);
const terminalPaperEvidencePath = new RegExp(`^/operator-dashboard/research-terminal/candidates/${studyUuid}/${studyUuid}/paper-evidence$`);

const parameterlessTargets = new Set([
  "/operator-dashboard/workspace-references",
  "/personal-portfolios",
  "/personal-watchlist",
  "/personal-price-alerts",
  "/strategy-searches",
  "/forward-tracking",
  "/research-results",
  "/research-campaigns",
  "/research-campaigns/options",
  "/historical-backtest",
  "/auto-search",
  "/prop-firm/rulebooks",
  "/personal-saved-screens",
  "/operator-dashboard/evidence-catalog",
  "/operator-dashboard/capture-availability",
  "/operator-dashboard/chart-series",
  "/operator-dashboard/research-terminal/overview",
  "/operator-dashboard/research-terminal/accounts",
  "/operator-dashboard/research-terminal/incubation",
  "/operator-dashboard/research-terminal/activation",
]);

const queryTargets: Record<string, { allowed: string[]; required?: string[] }> = {
  "/operator-dashboard/share-price-board": { allowed: [] },
  "/operator-dashboard/investment-opportunities": { allowed: [] },
  "/operator-dashboard/share-price-chart": { allowed: ["instrument_id", "as_of"], required: ["instrument_id"] },
  "/operator-dashboard/screener": { allowed: ["query", "asset_class", "filter", "sort", "instrument_id", "as_of", "limit", "offset"] },
  "/operator-dashboard/instruments": { allowed: ["query", "asset_class", "lifecycle_status", "limit", "offset"] },
  "/operator-dashboard/historical-datasets": { allowed: ["limit", "offset"] },
  "/operator-dashboard/data-health/assessments": {
    allowed: ["scope_type", "scope_value", "blocking", "max_action", "limit", "offset"],
  },
  "/operator-dashboard/feature-definitions": { allowed: ["family", "limit", "offset"] },
  "/operator-dashboard/paper-orders": {
    allowed: ["account_id", "instrument", "side", "lifecycle_status", "fill_state", "reconciliation_state", "limit", "offset"],
  },
  "/operator-dashboard/audit-events": { allowed: ["event_type", "actor", "start", "end", "limit", "offset"] },
  "/operator-dashboard/investment-theses": {
    allowed: ["instrument", "status", "review_state", "synthetic_demo", "limit", "offset"],
  },
  "/operator-dashboard/investment-portfolios": { allowed: ["status", "account_id", "limit", "offset"] },
  "/operator-dashboard/strategies": { allowed: ["family", "limit", "offset"] },
  "/operator-dashboard/experiments": { allowed: ["strategy_id", "limit", "offset"] },
  "/operator-dashboard/strategy-scorecards": { allowed: ["strategy_id", "status", "limit", "offset"] },
  "/operator-dashboard/feature-materializations": {
    allowed: ["feature_id", "instrument", "dataset_version", "decision_time", "limit", "offset"],
    required: ["feature_id", "instrument", "dataset_version", "decision_time"],
  },
  "/operator-dashboard/signals": {
    allowed: ["as_of", "status", "instrument", "strategy_version", "limit", "offset"],
    required: ["as_of"],
  },
  "/operator-dashboard/risk-decisions": {
    allowed: ["approved", "account_id", "policy_version_id", "business_date", "has_reservation", "limit", "offset"],
  },
  "/operator-dashboard/regime-runs": {
    allowed: ["instrument", "status", "model_version_id", "dataset_version", "limit", "offset"],
  },
  "/operator-dashboard/portfolio-construction-runs": {
    allowed: ["status", "policy_version_id", "regime_run_id", "limit", "offset"],
  },
  "/operator-dashboard/news-events": {
    allowed: ["instrument", "entity", "category", "start", "end", "correction_state", "limit", "offset"],
  },
  "/operator-dashboard/daily-summary": { allowed: ["day"] },
  "/personal-portfolios-combined": { allowed: ["currency"] },
  "/personal-ideas": { allowed: ["limit", "offset"] },
  "/strategy-log": { allowed: ["limit", "offset"] },
  "/personal-trade-journal": { allowed: ["limit", "offset"] },
  "/operator-dashboard/sre-overview": { allowed: ["service_version_id"] },
  "/operator-dashboard/strategy-lab/studies": { allowed: ["limit", "offset", "strategy_family", "instrument"] },
  "/operator-dashboard/opportunity-review": { allowed: ["limit"] },
  "/operator-dashboard/pit-evidence-coverage": { allowed: ["limit", "stale_after_hours"] },
  "/operator-dashboard/research-campaign-summary": { allowed: ["limit"] },
  "/operator-dashboard/research-terminal/reruns": { allowed: ["limit"] },
  "/operator-dashboard/research-terminal/validation": { allowed: ["limit"] },
  "/operator-dashboard/research-terminal/walk-forward": { allowed: ["limit", "study_id"] },
  "/operator-dashboard/research-terminal/candidates": { allowed: ["limit"] },
  "/operator-dashboard/research-terminal/compare": {
    allowed: ["study_id", "sort_dimension", "sort_metric", "sort_direction"],
    required: ["study_id"],
  },
  "/operator-dashboard/research-terminal/signals": { allowed: ["limit", "symbol"] },
  "/operator-dashboard/research-terminal/commands": { allowed: ["limit"] },
  "/operator-dashboard/research-terminal/paper-account": { allowed: ["account_id"], required: ["account_id"] },
};

export function allowedAuthorityTarget(target: string): boolean {
  const parsed = new URL(target, "http://dashboard.local");
  if (parsed.origin !== "http://dashboard.local") return false;
  const bare = parsed.search === "";
  if (bare && parameterlessTargets.has(parsed.pathname)) return true;
  if (bare && exactUuidPath.test(parsed.pathname)) return true;
  if (bare && personalPortfolioViewPath.test(parsed.pathname)) return true;
  if (bare && (personalJournalTradePath.test(parsed.pathname) || personalIdeaPath.test(parsed.pathname) || strategyLogPath.test(parsed.pathname) || researchResultPath.test(parsed.pathname) || researchCampaignPath.test(parsed.pathname))) return true;
  if (strategySearchPath.test(parsed.pathname)) return [...parsed.searchParams.keys()].every((key) => strategySearchKeys.has(key));
  if (parsed.pathname === "/personal-portfolios/instruments") {
    return [...parsed.searchParams.keys()].every((key) => personalPortfolioKeys.has(key));
  }
  if (bare && paperAccountReconciliationPath.test(parsed.pathname)) return true;
  if (bare && instrumentDetailPath.test(parsed.pathname)) return true;
  if (bare && (studyDetailPath.test(parsed.pathname) || studyTrialPath.test(parsed.pathname))) return true;
  if (bare && studyBreakEvenPath.test(parsed.pathname)) return true;
  if (bare && (terminalWalkForwardPath.test(parsed.pathname) || terminalCandidatePath.test(parsed.pathname))) return true;
  if (bare && terminalPaperEvidencePath.test(parsed.pathname)) return true;
  if (tradeLedgerPath.test(parsed.pathname)) {
    return [...parsed.searchParams.keys()].every((key) => tradeLedgerKeys.has(key));
  }
  if (equityDrawdownPath.test(parsed.pathname)) {
    return [...parsed.searchParams.keys()].every((key) => equityDrawdownKeys.has(key));
  }
  if (fundamentalsPath.test(parsed.pathname)) {
    return [...parsed.searchParams.keys()].every((key) => fundamentalsKeys.has(key));
  }
  if (performancePath.test(parsed.pathname)) {
    return [...parsed.searchParams.keys()].every((key) => performanceKeys.has(key));
  }
  if (studyTrialsPath.test(parsed.pathname)) {
    return [...parsed.searchParams.keys()].every((key) => studyTrialsKeys.has(key));
  }
  if (studyHeatmapPath.test(parsed.pathname)) {
    return [...parsed.searchParams.keys()].every((key) => studyHeatmapKeys.has(key));
  }
  if (studyRobustnessPath.test(parsed.pathname)) {
    return [...parsed.searchParams.keys()].every((key) => studyRobustnessKeys.has(key));
  }
  if (chartSeriesPath.test(parsed.pathname)) {
    return [...parsed.searchParams.keys()].every((key) => key === "instrument" || key === "max_points");
  }
  if (chartCandlesPath.test(parsed.pathname)) {
    return parsed.searchParams.has("timeframe")
      && [...parsed.searchParams.keys()].every((key) => key === "timeframe" || key === "end" || key === "limit");
  }
  if (chartIndicatorsPath.test(parsed.pathname)) {
    return parsed.searchParams.has("timeframe") && parsed.searchParams.has("indicator")
      && [...parsed.searchParams.keys()].every((key) => chartIndicatorsKeys.has(key));
  }
  const rule = queryTargets[parsed.pathname];
  if (!rule) return false;
  const allowed = new Set(rule.allowed);
  return (rule.required ?? []).every((key) => parsed.searchParams.has(key))
    && [...parsed.searchParams.keys()].every((key) => allowed.has(key));
}
