/**
 * Validated parser for the server's ``ResearchCampaignSummaryPage`` (``research-campaign-summary-v1``).
 *
 * A descriptive tabulation of recorded walk-forward reports: counts, never a verdict. Everything
 * is ``GROSS_NON_PROMOTABLE`` / ``SEARCH_NON_AUTHORITATIVE`` and the parser refuses a page that does
 * not carry those labels, that carries any rank/score/return/size/order/side/ready/verdict/p-value
 * style key at any depth, or whose entries contradict their own status. Fail closed (``null``):
 * nothing is defaulted or repaired.
 */

export const CAMPAIGN_SUMMARY_BANNER =
  "GROSS_NON_PROMOTABLE — search-tier counts of recorded walk-forward reports. No verdict, no ranking, no p-value, no profitability claim.";
export const CAMPAIGN_SUMMARY_LIMIT = 20;
export const CAMPAIGN_LABELS = ["GROSS_NON_PROMOTABLE", "SEARCH_NON_AUTHORITATIVE", "RESEARCH_ONLY"] as const;

export const CAMPAIGN_FORBIDDEN_KEYS: ReadonlySet<string> = new Set([
  "rank", "score", "expected_return", "size", "order", "buy", "sell", "ready", "verdict", "p_value", "fdr", "sharpe_deflated",
]);

export type CampaignFold = {
  fold: number;
  status: "SELECTED_ON_TRAIN" | "EXCLUDED_NO_ELIGIBLE_TRIAL_ON_TRAIN";
  train_intervals: number;
  purged_intervals: number;
  test_intervals: number;
  censored_intervals: number;
  eligible_trials: number;
  ineligible_trials: number;
  flags: string[];
  selected_trial_content_hash: string | null;
  train_selection_metric_value: string | null;
  selection_tie: boolean | null;
};
export type CampaignIntervalTotals = {
  purged_intervals: number; censored_intervals: number; excluded_folds: number; selected_folds: number; tied_selection_folds: number;
};
export type CampaignStudy = {
  study_id: string;
  status: "AVAILABLE" | "UNAVAILABLE";
  reason_codes: string[];
  walk_forward_report_hash: string | null;
  planned_trial_count: number | null;
  authority_rerun_hash: string | null;
  fold_count: number | null;
  folds: CampaignFold[];
  distinct_selected_trials: number | null;
  selection_counts: { trial_content_hash: string; count: number }[];
  interval_totals: CampaignIntervalTotals | null;
};
export type CampaignSummaryPage = {
  state: "AVAILABLE" | "UNAVAILABLE";
  as_of: string;
  limit: number;
  truncated: boolean;
  reason_codes: { study_id: string; code: string }[];
  labels: string[];
  claim_statement: "no profitability claim";
  holdout_boundary_exclusive: string;
  study_count: number;
  planned_trial_denominator_sum: number;
  planned_trial_denominator_complete: boolean;
  studies: CampaignStudy[];
  schema_version: "research-campaign-summary-v1";
  content_hash: string;
};

const PAGE_KEYS = [
  "state", "as_of", "limit", "truncated", "reason_codes", "labels", "claim_statement", "holdout_boundary_exclusive",
  "study_count", "planned_trial_denominator_sum", "planned_trial_denominator_complete", "studies", "schema_version", "content_hash",
] as const;
const FOLD_KEYS = [
  "fold", "status", "train_intervals", "purged_intervals", "test_intervals", "censored_intervals", "eligible_trials",
  "ineligible_trials", "flags", "selected_trial_content_hash", "train_selection_metric_value", "selection_tie",
] as const;
const TOTAL_KEYS = ["purged_intervals", "censored_intervals", "excluded_folds", "selected_folds", "tied_selection_folds"] as const;
const OPTIONAL_STUDY_KEYS = [
  "walk_forward_report_hash", "planned_trial_count", "authority_rerun_hash", "fold_count", "folds", "selection_stability", "interval_totals",
] as const;
const FOLD_SELECTED = "SELECTED_ON_TRAIN";
const FOLD_EXCLUDED = "EXCLUDED_NO_ELIGIBLE_TRIAL_ON_TRAIN";
const HASH = /^[0-9a-f]{64}$/;
const CODE = /^[A-Z][A-Z0-9_]{0,95}$/;
const STUDY_ID = /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$/;
const DECIMAL = /^-?\d{1,100}(\.\d{1,40})?$/;

type Obj = Record<string, unknown>;

function isObj(value: unknown): value is Obj {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function hasForbiddenCampaignKey(value: unknown): boolean {
  if (Array.isArray(value)) return value.some(hasForbiddenCampaignKey);
  if (!isObj(value)) return false;
  return Object.entries(value).some(([key, inner]) => CAMPAIGN_FORBIDDEN_KEYS.has(key.toLowerCase()) || hasForbiddenCampaignKey(inner));
}

function exactKeys(value: Obj, keys: readonly string[]): boolean {
  const own = Object.keys(value);
  return own.length === keys.length && keys.every((key) => Object.prototype.hasOwnProperty.call(value, key));
}

function isInstant(value: unknown): value is string {
  return typeof value === "string" && value.length <= 64 && !Number.isNaN(Date.parse(value));
}

function isCount(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 0 && value <= 1_000_000_000;
}

function codes(value: unknown): string[] | null {
  if (!Array.isArray(value) || value.length > 64) return null;
  return value.every((entry) => typeof entry === "string" && CODE.test(entry)) ? (value as string[]) : null;
}

function parseFold(raw: unknown): CampaignFold | null {
  if (!isObj(raw) || !exactKeys(raw, FOLD_KEYS)) return null;
  if (raw.status !== FOLD_SELECTED && raw.status !== FOLD_EXCLUDED) return null;
  const flags = codes(raw.flags);
  if (!flags) return null;
  for (const key of ["fold", "train_intervals", "purged_intervals", "test_intervals", "censored_intervals", "eligible_trials", "ineligible_trials"]) {
    if (!isCount(raw[key])) return null;
  }
  if (raw.status === FOLD_EXCLUDED) {
    if (raw.selected_trial_content_hash !== null || raw.train_selection_metric_value !== null || raw.selection_tie !== null) return null;
  } else {
    if (typeof raw.selected_trial_content_hash !== "string" || !HASH.test(raw.selected_trial_content_hash)) return null;
    if (typeof raw.train_selection_metric_value !== "string" || !DECIMAL.test(raw.train_selection_metric_value)) return null;
    if (typeof raw.selection_tie !== "boolean") return null;
  }
  return {
    fold: raw.fold as number, status: raw.status, train_intervals: raw.train_intervals as number,
    purged_intervals: raw.purged_intervals as number, test_intervals: raw.test_intervals as number,
    censored_intervals: raw.censored_intervals as number, eligible_trials: raw.eligible_trials as number,
    ineligible_trials: raw.ineligible_trials as number, flags,
    selected_trial_content_hash: raw.selected_trial_content_hash as string | null,
    train_selection_metric_value: raw.train_selection_metric_value as string | null,
    selection_tie: raw.selection_tie as boolean | null,
  };
}

function parseTotals(raw: unknown): CampaignIntervalTotals | null {
  if (!isObj(raw) || !exactKeys(raw, TOTAL_KEYS) || !TOTAL_KEYS.every((key) => isCount(raw[key]))) return null;
  return raw as unknown as CampaignIntervalTotals;
}

function parseStudy(raw: unknown): CampaignStudy | null {
  if (!isObj(raw) || hasForbiddenCampaignKey(raw)) return null;
  const keys = Object.keys(raw);
  if (!keys.includes("study_id") || !keys.includes("status") || !keys.includes("reason_codes")) return null;
  const allowed = new Set<string>(["study_id", "status", "reason_codes", ...OPTIONAL_STUDY_KEYS]);
  if (!keys.every((key) => allowed.has(key))) return null;
  if (typeof raw.study_id !== "string" || !STUDY_ID.test(raw.study_id)) return null;
  if (raw.status !== "AVAILABLE" && raw.status !== "UNAVAILABLE") return null;
  const reasonCodes = codes(raw.reason_codes);
  if (!reasonCodes) return null;
  if (raw.status === "AVAILABLE" && reasonCodes.length > 0) return null;
  if (raw.status === "UNAVAILABLE" && reasonCodes.length === 0) return null;
  const reportHash = raw.walk_forward_report_hash;
  const rerunHash = raw.authority_rerun_hash;
  if (reportHash !== undefined && (typeof reportHash !== "string" || !HASH.test(reportHash))) return null;
  if (rerunHash !== undefined && (typeof rerunHash !== "string" || !HASH.test(rerunHash))) return null;
  if (raw.planned_trial_count !== undefined && !isCount(raw.planned_trial_count)) return null;
  let folds: CampaignFold[] = [];
  let distinct: number | null = null;
  let selectionCounts: { trial_content_hash: string; count: number }[] = [];
  let totals: CampaignIntervalTotals | null = null;
  const hasTables = raw.folds !== undefined || raw.fold_count !== undefined || raw.selection_stability !== undefined || raw.interval_totals !== undefined;
  if (hasTables) {
    if (raw.folds === undefined || raw.fold_count === undefined || raw.selection_stability === undefined || raw.interval_totals === undefined) return null;
    if (!Array.isArray(raw.folds) || raw.folds.length > 1000 || raw.fold_count !== raw.folds.length) return null;
    const parsedFolds = raw.folds.map(parseFold);
    if (parsedFolds.some((fold) => fold === null)) return null;
    folds = parsedFolds as CampaignFold[];
    const stability = raw.selection_stability;
    if (!isObj(stability) || !exactKeys(stability, ["distinct_selected_trials", "selection_count_by_trial_content_hash"])) return null;
    const byHash = stability.selection_count_by_trial_content_hash;
    if (!isCount(stability.distinct_selected_trials) || !isObj(byHash)) return null;
    selectionCounts = [];
    for (const [hash, count] of Object.entries(byHash)) {
      if (!HASH.test(hash) || !isCount(count) || count < 1) return null;
      selectionCounts.push({ trial_content_hash: hash, count });
    }
    if (selectionCounts.length !== stability.distinct_selected_trials) return null;
    distinct = stability.distinct_selected_trials;
    totals = parseTotals(raw.interval_totals);
    if (!totals) return null;
    if (totals.selected_folds !== folds.filter((fold) => fold.status === FOLD_SELECTED).length) return null;
    if (totals.excluded_folds !== folds.filter((fold) => fold.status === FOLD_EXCLUDED).length) return null;
  }
  if (raw.status === "AVAILABLE" && (!hasTables || reportHash === undefined || rerunHash === undefined || raw.planned_trial_count === undefined)) return null;
  return {
    study_id: raw.study_id, status: raw.status, reason_codes: reasonCodes,
    walk_forward_report_hash: (reportHash as string | undefined) ?? null,
    planned_trial_count: (raw.planned_trial_count as number | undefined) ?? null,
    authority_rerun_hash: (rerunHash as string | undefined) ?? null,
    fold_count: hasTables ? folds.length : null, folds, distinct_selected_trials: distinct, selection_counts: selectionCounts,
    interval_totals: totals,
  };
}

/** Returns the validated page, or ``null`` on any shape mismatch, forbidden key, missing label or contradiction. */
export function parseCampaignSummary(raw: unknown): CampaignSummaryPage | null {
  if (!isObj(raw) || hasForbiddenCampaignKey(raw) || !exactKeys(raw, PAGE_KEYS)) return null;
  if (raw.state !== "AVAILABLE" && raw.state !== "UNAVAILABLE") return null;
  if (!isInstant(raw.as_of) || !isInstant(raw.holdout_boundary_exclusive)) return null;
  if (!isCount(raw.limit) || raw.limit < 1 || raw.limit > 50 || typeof raw.truncated !== "boolean") return null;
  if (raw.claim_statement !== "no profitability claim") return null;
  if (raw.schema_version !== "research-campaign-summary-v1") return null;
  if (typeof raw.content_hash !== "string" || !HASH.test(raw.content_hash)) return null;
  const labels = raw.labels;
  if (!Array.isArray(labels) || labels.length !== CAMPAIGN_LABELS.length
    || !CAMPAIGN_LABELS.every((label, index) => labels[index] === label)) return null;
  if (!isCount(raw.study_count) || !isCount(raw.planned_trial_denominator_sum) || typeof raw.planned_trial_denominator_complete !== "boolean") return null;
  if (!Array.isArray(raw.reason_codes) || raw.reason_codes.length > 1000 || !Array.isArray(raw.studies) || raw.studies.length > 50) return null;
  const reasonCodes: { study_id: string; code: string }[] = [];
  for (const entry of raw.reason_codes) {
    if (!isObj(entry) || !exactKeys(entry, ["study_id", "code"])) return null;
    if (typeof entry.study_id !== "string" || (entry.study_id !== "" && !STUDY_ID.test(entry.study_id))) return null;
    if (typeof entry.code !== "string" || !CODE.test(entry.code)) return null;
    reasonCodes.push({ study_id: entry.study_id, code: entry.code });
  }
  const studies: CampaignStudy[] = [];
  for (const entry of raw.studies) {
    const study = parseStudy(entry);
    if (!study) return null;
    studies.push(study);
  }
  if (raw.study_count !== studies.length) return null;
  if (raw.state === "AVAILABLE" && (studies.length === 0 || reasonCodes.length > 0 || studies.some((study) => study.status !== "AVAILABLE"))) return null;
  if (raw.state === "UNAVAILABLE" && reasonCodes.length === 0) return null;
  return {
    state: raw.state, as_of: raw.as_of, limit: raw.limit, truncated: raw.truncated, reason_codes: reasonCodes,
    labels: [...CAMPAIGN_LABELS], claim_statement: raw.claim_statement, holdout_boundary_exclusive: raw.holdout_boundary_exclusive,
    study_count: raw.study_count, planned_trial_denominator_sum: raw.planned_trial_denominator_sum,
    planned_trial_denominator_complete: raw.planned_trial_denominator_complete, studies,
    schema_version: raw.schema_version, content_hash: raw.content_hash,
  };
}
