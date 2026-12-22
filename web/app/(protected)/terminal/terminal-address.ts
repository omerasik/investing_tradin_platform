import type { ChartSeriesRef, ComparisonSort, StrategyLabDatasetRef } from "../../lib/data-access";

/**
 * The candidate review's address: which part is open, which market, studies and candidate are chosen.
 * One validated contract for every link that leads here or back; malformed values are dropped, never echoed.
 */
export const COMPARE_MAX_STUDIES = 20;
export const STUDY_PAGE_LIMIT = 50;
export const MAX_STUDY_OFFSET = 10_000;

export const TERMINAL_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT"] as const;
export type TerminalSymbol = typeof TERMINAL_SYMBOLS[number];

export function terminalSymbol(value: unknown): TerminalSymbol | undefined {
  return TERMINAL_SYMBOLS.find((symbol) => symbol === value);
}

/** Only the read model's exact catalogue association can establish a study's symbol. */
export function matchesSymbol(study: { instrument: string | null; instrument_source: string }, symbol: TerminalSymbol): boolean {
  return study.instrument_source === "RESEARCH_WINDOW_CATALOGUE" && study.instrument === symbol;
}

export function studyOffset(value: string | undefined): number {
  return value && /^\d{1,5}$/.test(value) && Number(value) <= MAX_STUDY_OFFSET ? Number(value) : 0;
}

export const VIEWS = ["steps", "compare", "candidates", "paper", "commands"] as const;
export type View = typeof VIEWS[number];

/** An address without a part opens the one that shows what it names. */
export function viewOf(raw: TerminalParams, selection: CompareSelection): View {
  const asked = VIEWS.find((view) => view === first(raw.view));
  if (asked) return asked;
  if (selection.paperStudy && selection.paperTrial) return "candidates";
  return selection.studies.length || selection.symbol || selection.series || raw.study_offset !== undefined ? "compare" : "steps";
}

/** One part of the candidate review, with the choices made so far. */
export function reviewHref(view: View, selection?: CompareSelection, hash = ""): string {
  const query = terminalQuery(selection);
  if (view !== "steps" || query.size) query.set("view", view);
  return `/terminal${query.size ? `?${query}` : ""}${hash}`;
}

export type CompareSelection = { symbol?: TerminalSymbol; studies: string[]; metric?: string; sort?: ComparisonSort;
  studyOffset?: number; paperStudy?: string; paperTrial?: string; series?: string };

export function strategyLabHref(studyId?: string, trialId?: string, selection?: CompareSelection): string {
  const query = new URLSearchParams();
  if (studyId) query.set("study", studyId);
  if (trialId) query.set("trial", trialId);
  if (selection?.symbol) query.set("instrument", selection.symbol);
  const context = terminalQuery(selection).toString();
  if (context) query.set("terminal_context", context);
  return `/strategy-lab${query.size ? `?${query}` : ""}${trialId ? "#trial-detail" : ""}`;
}

/** Opens one candidate and keeps the comparison it was chosen from. */
export function candidateHref(studyId: string, trialId: string, selection?: CompareSelection): string {
  return reviewHref("candidates", { ...selection, studies: selection?.studies ?? [], paperStudy: studyId, paperTrial: trialId }, "#opportunity-detail");
}

/** One URL context for study paging, comparison and candidate review. */
export function terminalQuery(selection?: CompareSelection): URLSearchParams {
  const query = new URLSearchParams();
  if (selection?.studyOffset) query.set("study_offset", String(selection.studyOffset));
  if (selection?.paperStudy && selection.paperTrial) {
    query.set("paper_study", selection.paperStudy);
    query.set("paper_trial", selection.paperTrial);
  }
  if (selection?.symbol) query.set("symbol", selection.symbol);
  if (selection?.series) query.set("series", selection.series);
  for (const id of selection?.studies ?? []) query.append("compare_study", id);
  if (selection?.metric) query.set("compare_metric", selection.metric);
  if (selection?.sort) {
    query.set("compare_dimension", selection.sort.dimension);
    query.set("compare_direction", selection.sort.direction);
  }
  return query;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const HASH = /^[0-9a-f]{64}$/;
const METRIC = /^[a-z][a-z0-9_]{0,63}$/;
export type TerminalParams = Record<string, string | string[] | undefined>;
const first = (value: string | string[] | undefined) => Array.isArray(value) ? value[0] : value;

/** The same validated Terminal URL contract on every return path; no redirect URL is accepted. */
export function compareSelection(raw: TerminalParams): CompareSelection {
  const studies = [...new Set(([] as string[]).concat(raw.compare_study ?? []).filter(id => UUID.test(id)))].slice(0, COMPARE_MAX_STUDIES);
  const metricText = first(raw.compare_metric);
  const metric = metricText && METRIC.test(metricText) ? metricText : undefined;
  const dimension = first(raw.compare_dimension), direction = first(raw.compare_direction);
  const paperStudy = first(raw.paper_study), paperTrial = first(raw.paper_trial);
  const series = first(raw.series);
  return { studies, metric, symbol: terminalSymbol(first(raw.symbol)),
    series: series && HASH.test(series) ? series : undefined,
    sort: metric && (dimension === "SEARCH" || dimension === "DECIMAL_BASELINE") && (direction === "ASC" || direction === "DESC")
      ? {dimension, metric, direction} : undefined,
    studyOffset: studyOffset(first(raw.study_offset)),
    ...(paperStudy && paperTrial && UUID.test(paperStudy) && UUID.test(paperTrial) ? {paperStudy, paperTrial} : {}),
  };
}

/** Transport terminalQuery verbatim through pages whose own paging uses different offsets. */
export function terminalContext(value: unknown): CompareSelection {
  const raw: TerminalParams = Object.create(null);
  if (typeof value === "string" && value.length <= 4096) {
    const query = new URLSearchParams(value);
    for (const key of query.keys()) raw[key] = query.getAll(key);
  }
  return compareSelection(raw);
}

/** Only exact catalogue identities can select a historical research window. */
export function researchChart(charts: ChartSeriesRef[] | undefined, symbol: string | undefined,
  manifest?: string, binding?: Pick<StrategyLabDatasetRef, "dataset_version_id" | "content_hash">,
): { series?: ChartSeriesRef; reason?: string } {
  if (!charts) return {reason: "The price catalogue is unavailable."};
  if ((symbol !== undefined && !terminalSymbol(symbol)) || (!symbol && !manifest)) return {reason: "Choose BTCUSDT, ETHUSDT or SOLUSDT to see its research chart."};
  const matches = charts.filter(item => item.frame_kind === "T2_ARCHIVE_OHLCV_1M" && item.window
    && terminalSymbol(item.instrument) && (!symbol || item.instrument === symbol) && UUID.test(item.dataset_version_id) && HASH.test(item.manifest_hash)
    && HASH.test(item.window.content_hash) && (!manifest || item.manifest_hash === manifest)
    && (!binding || (item.dataset_version_id === binding.dataset_version_id && item.window.content_hash === binding.content_hash)));
  return matches.length === 1 ? {series: matches[0]} : {reason: matches.length
    ? `Several price histories match ${symbol ?? "this request"}, so none is chosen for you.`
    : `No exact price history for ${symbol ?? "this request"} is in the catalogue.`};
}

export function researchChartHref(series: ChartSeriesRef, selection?: CompareSelection): string {
  const query = new URLSearchParams({series: series.manifest_hash});
  if (series.instrument) query.set("symbol", series.instrument);
  const context = terminalQuery({...selection, studies: selection?.studies ?? [], series: selection?.series ?? series.manifest_hash}).toString();
  if (context) query.set("terminal_context", context);
  return `/chart?${query.toString()}`;
}

