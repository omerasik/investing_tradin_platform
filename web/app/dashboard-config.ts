import { existsSync, readFileSync } from "node:fs";
import { isAbsolute, join } from "node:path";
import { env } from "node:process";

/**
 * The deployment the dashboard is running in. ``HOSTED`` is established from the platform itself
 * (Cloud Run's reserved ``K_SERVICE``/``K_REVISION`` variables, which a deployer cannot set), never
 * from a hostname or a guess. When nothing establishes it the answer is ``UNKNOWN``, not ``LOCAL``.
 */
export type AppEnvironment = "LOCAL" | "CI" | "PAPER" | "STAGING" | "HOSTED" | "UNKNOWN";

export type EnvironmentInfo = {
  environment: AppEnvironment;
  /** Where the value came from, for the technical detail of the environment indicator. */
  source: string;
  /** Platform detail (service and revision) when the platform reported it. */
  detail?: string;
};

const DECLARED = new Set(["LOCAL", "CI", "PAPER", "STAGING"]);
const PLATFORM_NAME = /^[a-z0-9][a-z0-9-]{0,62}$/;

export function resolveEnvironmentInfo(rawEnv: unknown, processEnv: Record<string, string | undefined> = env): EnvironmentInfo {
  const fromProcess = processEnv.TRADE_PLATFORM_ENVIRONMENT;
  if (fromProcess && DECLARED.has(fromProcess)) {
    return { environment: fromProcess as AppEnvironment, source: "TRADE_PLATFORM_ENVIRONMENT" };
  }
  if (processEnv.CI === "true" || processEnv.GITHUB_ACTIONS === "true") {
    return { environment: "CI", source: "CI runner" };
  }
  if (typeof rawEnv === "string" && DECLARED.has(rawEnv.toUpperCase())) {
    return { environment: rawEnv.toUpperCase() as AppEnvironment, source: "dashboard config" };
  }
  const service = processEnv.K_SERVICE;
  const revision = processEnv.K_REVISION;
  if (service && revision && PLATFORM_NAME.test(service) && PLATFORM_NAME.test(revision)) {
    return { environment: "HOSTED", source: "Cloud Run runtime", detail: `Cloud Run service ${service}, revision ${revision}` };
  }
  if (processEnv.NODE_ENV === "development") {
    return { environment: "LOCAL", source: "development server" };
  }
  return { environment: "UNKNOWN", source: "not established" };
}

export type DashboardConfig = {
  environment: AppEnvironment;
  environmentInfo: EnvironmentInfo;
  apiBaseUrl?: string;
  operatorTokenEnv?: string;
  operatorTokenFile?: string;
  returnProvider?: string;
  returnAccount?: string;
  investmentThesisId?: string;
  investmentPortfolioId?: string;
  paperOrderIntentId?: string;
  paperAccountId?: string;
  strategyId?: string;
  experimentId?: string;
  promotionDecisionId?: string;
  featureDefinitionId?: string;
  featureInstrument?: string;
  featureDatasetVersion?: string;
  featureDecisionTime?: string;
  scorecardId?: string;
  regimeRunId?: string;
  portfolioConstructionRunId?: string;
  newsInstrument?: string;
  sreServiceVersionId?: string;
  dashboardOrigin: string;
};

function optionalText(value: unknown, field: string): string | undefined {
  if (value === undefined) return undefined;
  if (typeof value !== "string" || !value.trim()) throw new Error(`invalid_dashboard_config_${field}`);
  return value.trim();
}

function validateUrl(value: string | undefined, field: string): string | undefined {
  if (!value) return undefined;
  const url = new URL(value);
  if (url.protocol !== "https:" && !(url.protocol === "http:" && ["localhost", "127.0.0.1"].includes(url.hostname))) {
    throw new Error(`invalid_dashboard_config_${field}`);
  }
  return url.toString().replace(/\/$/, "");
}

function validateEnvReference(value: string | undefined): string | undefined {
  if (!value) return undefined;
  if (!/^[A-Z][A-Z0-9_]*$/.test(value)) throw new Error("invalid_dashboard_config_operator_token_env");
  return value;
}

function validateSecretFile(value: string | undefined): string | undefined {
  if (!value) return undefined;
  if (!isAbsolute(value)) throw new Error("invalid_dashboard_config_operator_token_file");
  return value;
}

/**
 * Load deployment-owned, non-secret configuration at request time.
 * `dashboard.config.json` is deliberately ignored by source control; the example
 * manifest documents the contract. Environment settings remain a compatibility
 * fallback for existing deployments.
 */
export function loadDashboardConfig(): DashboardConfig {
  const path = env.TRADE_PLATFORM_DASHBOARD_CONFIG_PATH ?? join(/* turbopackIgnore: true */ process.cwd(), "dashboard.config.json");
  let raw: Record<string, unknown> = {};
  if (existsSync(path)) {
    try {
      const parsed: unknown = JSON.parse(readFileSync(path, "utf8"));
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("invalid_dashboard_config_document");
      raw = parsed as Record<string, unknown>;
    } catch (error) {
      if (error instanceof Error && error.message.startsWith("invalid_dashboard_config")) throw error;
      throw new Error("invalid_dashboard_config_document");
    }
  }
  const operatorTokenFile = validateSecretFile(optionalText(raw.operator_token_file, "operator_token_file"));
  const operatorTokenEnv = validateEnvReference(optionalText(raw.operator_token_env ?? (operatorTokenFile ? undefined : "TRADE_PLATFORM_OPERATOR_TOKEN"), "operator_token_env"));
  if (operatorTokenFile && operatorTokenEnv) throw new Error("invalid_dashboard_config_operator_token_reference");
  const environmentInfo = resolveEnvironmentInfo(raw.environment);
  return {
    environment: environmentInfo.environment,
    environmentInfo,
    apiBaseUrl: validateUrl(optionalText(raw.api_base_url ?? env.TRADE_PLATFORM_API_BASE_URL, "api_base_url"), "api_base_url"),
    operatorTokenEnv,
    operatorTokenFile,
    returnProvider: optionalText(raw.return_provider ?? env.TRADE_PLATFORM_RETURN_PROVIDER, "return_provider"),
    returnAccount: optionalText(raw.return_account ?? env.TRADE_PLATFORM_RETURN_ACCOUNT, "return_account"),
    investmentThesisId: optionalText(raw.investment_thesis_id ?? env.TRADE_PLATFORM_INVESTMENT_THESIS_ID, "investment_thesis_id"),
    investmentPortfolioId: optionalText(raw.investment_portfolio_id ?? env.TRADE_PLATFORM_INVESTMENT_PORTFOLIO_ID, "investment_portfolio_id"),
    paperOrderIntentId: optionalText(raw.paper_order_intent_id ?? env.TRADE_PLATFORM_PAPER_ORDER_INTENT_ID, "paper_order_intent_id"),
    paperAccountId: optionalText(raw.paper_account_id ?? env.TRADE_PLATFORM_PAPER_ACCOUNT_ID, "paper_account_id"),
    strategyId: optionalText(raw.strategy_id ?? env.TRADE_PLATFORM_STRATEGY_ID, "strategy_id"),
    experimentId: optionalText(raw.experiment_id ?? env.TRADE_PLATFORM_EXPERIMENT_ID, "experiment_id"),
    promotionDecisionId: optionalText(raw.promotion_decision_id ?? env.TRADE_PLATFORM_PROMOTION_DECISION_ID, "promotion_decision_id"),
    featureDefinitionId: optionalText(raw.feature_definition_id ?? env.TRADE_PLATFORM_FEATURE_DEFINITION_ID, "feature_definition_id"),
    featureInstrument: optionalText(raw.feature_instrument ?? env.TRADE_PLATFORM_FEATURE_INSTRUMENT, "feature_instrument"),
    featureDatasetVersion: optionalText(raw.feature_dataset_version ?? env.TRADE_PLATFORM_FEATURE_DATASET_VERSION, "feature_dataset_version"),
    featureDecisionTime: optionalText(raw.feature_decision_time ?? env.TRADE_PLATFORM_FEATURE_DECISION_TIME, "feature_decision_time"),
    scorecardId: optionalText(raw.scorecard_id ?? env.TRADE_PLATFORM_SCORECARD_ID, "scorecard_id"),
    regimeRunId: optionalText(raw.regime_run_id ?? env.TRADE_PLATFORM_REGIME_RUN_ID, "regime_run_id"),
    portfolioConstructionRunId: optionalText(raw.portfolio_construction_run_id ?? env.TRADE_PLATFORM_PORTFOLIO_CONSTRUCTION_RUN_ID, "portfolio_construction_run_id"),
    newsInstrument: optionalText(raw.news_instrument ?? env.TRADE_PLATFORM_NEWS_INSTRUMENT, "news_instrument"),
    sreServiceVersionId: optionalText(raw.sre_service_version_id ?? env.TRADE_PLATFORM_SRE_SERVICE_VERSION_ID, "sre_service_version_id"),
    dashboardOrigin: validateUrl(optionalText(raw.dashboard_origin ?? env.TRADE_PLATFORM_DASHBOARD_ORIGIN ?? "http://127.0.0.1:3000", "dashboard_origin"), "dashboard_origin")!,
  };
}

export function resolveDashboardOperatorToken(config: DashboardConfig): string | undefined {
  if (config.operatorTokenEnv) return env[config.operatorTokenEnv];
  try { return config.operatorTokenFile ? readFileSync(config.operatorTokenFile, "utf8").trim() || undefined : undefined; }
  catch { return undefined; }
}

/** Phase 1B replay display. The API separately enforces read-only access. */
export function isPhase1BArchiveReplay(): boolean {
  return env.TRADE_PLATFORM_LITE === "1" && env.TRADE_PLATFORM_PHASE1B_REPLAY === "1";
}

/** A real sealed dataset is published to this environment (operator-declared label; display only). */
export function realSealedDatasetLabel(): string | undefined {
  const value = env.TRADE_PLATFORM_REAL_SEALED_DATASET?.trim();
  return value && /^[A-Za-z0-9._-]{1,120}$/.test(value) ? value : undefined;
}

/** Display provenance for isolated development datasets. This grants no authority. */
export function isSyntheticTerminalFixture(): boolean {
  return env.TRADE_PLATFORM_LITE === "1" && (env.TRADE_PLATFORM_PHASE1A_SYNTHETIC === "1"
    || (isPhase1BArchiveReplay() && env.TRADE_PLATFORM_PHASE1B_SYNTHETIC === "1"));
}
