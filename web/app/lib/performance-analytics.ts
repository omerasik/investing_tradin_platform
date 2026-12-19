/**
 * PERFORMANCE-ANALYTICS-1: pure contract helpers for the read-only Performance Analytics workspace.
 *
 * Nothing here computes a financial value. Every figure a reader sees is the backend's exact decimal text
 * (produced by the pinned Phase C calculation modules); the only numeric conversion is ``plotNumber`` for
 * chart placement and heat-map shading, and a value it cannot convert is left out and counted -- never zero.
 * The rolling assumptions are the operator's: this module validates their shape, it never supplies a default.
 */

/** Presentation-only conversion (same rule as the Trade Explorer's): ``null``, never ``0``, when not a finite number. */
export function plotNumber(text: string): number | null {
  if (!/^-?\d+(\.\d+)?$/.test(text)) return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : null;
}

export type SectionState = "COMPLETE" | "PARTIAL" | "UNAVAILABLE" | "NOT_CONFIGURED";
export type ViewState = "COMPLETE" | "PARTIAL" | "UNAVAILABLE";
export type Axis = "BAR_INDEX" | "CALENDAR_DATE";

export type MetricCell = { value: string | null; reason: string | null };
export type RollingWindow = {
  start_bar_index: number;
  end_bar_index: number;
  start_date?: string;
  end_date?: string;
  complete: boolean;
  metrics: Record<string, MetricCell>;
};
export type DrawdownEpisode = {
  peak_bar_index: number;
  trough_bar_index: number;
  recovery_bar_index: number | null;
  depth: string;
  bars_peak_to_trough: number;
  bars_trough_to_recovery: number | null;
  bars_underwater: number;
  recovered: boolean;
  peak_date?: string | null;
  trough_date?: string;
  recovery_date?: string | null;
};
export type Bucket = {
  kind: string;
  label: string;
  start: string;
  end: string;
  observed_periods: number;
  missing_periods: number;
  expected_periods: number | null;
  status: "COMPLETE" | "PARTIAL" | "UNAVAILABLE";
  reasons: string[];
  value: string | null;
};
export type Assumptions = {
  window_length: number;
  valuation_frequency: string;
  periods_per_year: number;
  risk_free_per_period: string;
  source: string;
  verification: string;
};
export type Definition = { name: string; unit: string; formula: string };

type Section = { state: SectionState; reason?: string | null; detail?: string | null };
export type DrawdownSection = Section & {
  axis?: Axis; calculation_version?: string; input_hash?: string; result_hash?: string; observations?: number;
  max_drawdown?: string; longest_underwater_bars?: number; current_drawdown?: string; current_underwater_bars?: number;
  ulcer_index?: string; time_underwater_fraction?: string; final_equity?: string; episode_count?: number;
  episodes?: DrawdownEpisode[]; reconciled_with?: string;
};
export type RollingSection = Section & {
  axis?: Axis; assumptions?: Assumptions; calculation_version?: string; input_hash?: string; result_hash?: string;
  observations?: number; window_length?: number; has_benchmark?: boolean; complete_windows?: number; window_count?: number;
  metric_names?: string[]; windows?: RollingWindow[]; required_assumptions?: string[]; missing_assumptions?: string[];
};
export type CalendarSection = Section & {
  axis?: Axis; calculation_version?: string; input_hash?: string; result_hash?: string; observations?: number;
  coverage_start?: string; coverage_end?: string; as_of?: string; as_of_basis?: string;
  monthly?: Bucket[]; quarterly?: Bucket[]; annual?: Bucket[]; year_to_date?: Bucket;
  heatmap?: Array<{ year: number; cells: Array<Bucket | null> }>;
};
export type BenchmarkSection = Section & {
  axis?: Axis; calculation_version?: string; input_hash?: string; result_hash?: string; observations?: number;
  periods_per_year?: number; metrics?: Record<string, { value: string | null; unit: string; reason: string | null }>;
};

export type PerformanceView = {
  state: ViewState;
  experiment_id: string;
  evidence_classification: string;
  reason: string | null;
  schema_version: string | null;
  ledger_id: string | null;
  equity_evidence_id: string | null;
  equity_content_hash: string | null;
  dataset_version: string | null;
  strategy_version: string | null;
  instrument_id: string | null;
  cost_model_version: string | null;
  evidence_tier: string | null;
  claim_ceiling: string | null;
  first_bar_at: string | null;
  last_bar_at: string | null;
  bar_count: number | null;
  period_count: number | null;
  axis: Axis | null;
  bar_calendar: { state?: string; reason?: string; checked_points?: number; timeline_hash?: string };
  input_quantization: { decimals?: number; rounding?: string; max_abs_difference?: string };
  assumptions: Assumptions | null;
  limitations: string[];
  definitions: Definition[];
  drawdown: DrawdownSection | Record<string, never>;
  rolling: RollingSection | Record<string, never>;
  calendar: CalendarSection | Record<string, never>;
  benchmark: BenchmarkSection | Record<string, never>;
};

const SECTION_STATES = new Set(["COMPLETE", "PARTIAL", "UNAVAILABLE", "NOT_CONFIGURED"]);

/** Fail closed on a response that is not the contract: an unknown state is never rendered as data. */
export function contractProblem(view: PerformanceView): string | null {
  if (!["COMPLETE", "PARTIAL", "UNAVAILABLE"].includes(view.state)) return "Unknown overall state.";
  if (view.state === "UNAVAILABLE" && view.reason) return null;
  for (const name of ["drawdown", "rolling", "calendar", "benchmark"] as const) {
    const state = (view[name] as { state?: string }).state;
    if (!state || !SECTION_STATES.has(state)) return `Section “${name}” has no recognised state.`;
  }
  return null;
}

// ---------------------------------------------------------------------------------------------
// Operator-declared rolling assumptions (query string). Nothing is defaulted.
// ---------------------------------------------------------------------------------------------

export const FREQUENCIES = ["DAILY", "WEEKLY", "MONTHLY", "QUARTERLY", "ANNUAL"] as const;
export type Frequency = (typeof FREQUENCIES)[number];

export type PerformanceQuery = {
  window_length: string;
  valuation_frequency: string;
  periods_per_year: string;
  risk_free_per_period: string;
  metric: string;
};

const single = (value: string | string[] | undefined): string => (Array.isArray(value) ? value[0] ?? "" : value ?? "");

/** Keep only well-formed values; anything else is dropped with a notice (never repaired or replaced). */
export function parsePerformanceQuery(raw: Record<string, string | string[] | undefined>): {
  query: PerformanceQuery; notices: string[];
} {
  const notices: string[] = [];
  const clean = (name: keyof PerformanceQuery, ok: (text: string) => boolean, what: string): string => {
    const text = single(raw[name]).trim();
    if (text === "") return "";
    if (ok(text)) return text;
    notices.push(`${what} “${text.slice(0, 40)}” was ignored.`);
    return "";
  };
  const query: PerformanceQuery = {
    window_length: clean("window_length", (t) => /^\d{1,6}$/.test(t) && Number(t) >= 2 && Number(t) <= 100_000, "Window length"),
    valuation_frequency: clean("valuation_frequency", (t) => (FREQUENCIES as readonly string[]).includes(t), "Valuation frequency"),
    periods_per_year: clean("periods_per_year", (t) => /^\d{1,3}$/.test(t) && Number(t) >= 1 && Number(t) <= 366, "Periods per year"),
    risk_free_per_period: clean("risk_free_per_period", (t) => /^[0-9]+(\.[0-9]{1,18})?$/.test(t) && t.length <= 40, "Risk-free rate per period"),
    metric: clean("metric", (t) => /^[a-z_]{1,40}$/.test(t), "Metric"),
  };
  return { query, notices };
}

/** The backend query: only the four assumptions, and only those the operator supplied. */
export function performanceBackendQuery(query: PerformanceQuery): string {
  const params = new URLSearchParams();
  for (const name of ["window_length", "valuation_frequency", "periods_per_year", "risk_free_per_period"] as const) {
    if (query[name] !== "") params.set(name, query[name]);
  }
  return params.toString();
}

export function performanceHref(experimentId: string, query: Partial<PerformanceQuery> = {}): string {
  const params = new URLSearchParams();
  for (const [name, value] of Object.entries(query)) if (value) params.set(name, value);
  const search = params.toString();
  return `/backtests/${experimentId}/performance${search ? `?${search}` : ""}`;
}

// ---------------------------------------------------------------------------------------------
// Rolling metrics: names, labels, series for the chart
// ---------------------------------------------------------------------------------------------

export type MetricKind = "percent" | "ratio";
export const METRIC_LABELS: Record<string, { label: string; kind: MetricKind }> = {
  total_return: { label: "Return", kind: "percent" },
  annualized_return: { label: "Annualized return", kind: "percent" },
  annualized_volatility: { label: "Volatility (annualized)", kind: "percent" },
  sharpe: { label: "Sharpe", kind: "ratio" },
  sortino: { label: "Sortino", kind: "ratio" },
  max_drawdown: { label: "Max drawdown (window)", kind: "percent" },
  tracking_error: { label: "Tracking error", kind: "percent" },
  information_ratio: { label: "Information ratio", kind: "ratio" },
  beta: { label: "Beta", kind: "ratio" },
  correlation: { label: "Correlation", kind: "ratio" },
  alpha_annualized: { label: "Alpha (annualized)", kind: "percent" },
  mean_active_return_annualized: { label: "Active return (annualized)", kind: "percent" },
  up_capture: { label: "Up capture", kind: "ratio" },
  down_capture: { label: "Down capture", kind: "ratio" },
};

/** Chart-tab order: the requested four first, then the rest in a stable order. */
export function orderedMetricNames(names: readonly string[]): string[] {
  const first = ["total_return", "annualized_volatility", "sharpe", "sortino", "max_drawdown", "annualized_return"];
  const known = Object.keys(METRIC_LABELS);
  return [...first, ...known.filter((n) => !first.includes(n))].filter((n) => names.includes(n));
}

export type RollingPoint = { index: number; time: string | null; value: number | null; exact: string | null; reason: string | null };

/** One metric across every window; a window without a value stays in the series as a gap with its reason. */
export function rollingPoints(windows: readonly RollingWindow[], metric: string): { points: RollingPoint[]; undrawable: number } {
  let undrawable = 0;
  const points = windows.map((w) => {
    const cell = w.metrics[metric];
    const exact = cell?.value ?? null;
    const value = exact === null ? null : plotNumber(exact);
    if (exact !== null && value === null) undrawable += 1;
    return { index: w.end_bar_index, time: w.end_date ?? null, value, exact, reason: cell?.reason ?? (w.complete ? null : "WINDOW_INCOMPLETE") };
  });
  return { points, undrawable };
}

export function missingCount(points: readonly RollingPoint[]): number {
  return points.filter((p) => p.exact === null).length;
}

// ---------------------------------------------------------------------------------------------
// Heat map shading (presentation only)
// ---------------------------------------------------------------------------------------------

/** 0 = no shading, 1-4 = stronger; the sign comes from the exact text, the step from a fixed 2.5 % ladder. */
export function heatStep(exact: string | null): { sign: "positive" | "negative" | "zero" | null; step: number } {
  if (exact === null) return { sign: null, step: 0 };
  const value = plotNumber(exact);
  if (value === null) return { sign: null, step: 0 };
  if (value === 0) return { sign: "zero", step: 0 };
  return { sign: value > 0 ? "positive" : "negative", step: Math.min(4, Math.max(1, Math.ceil(Math.abs(value) / 0.025))) };
}

export const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"] as const;

/** Plain-language reason for a stable reason code; unknown codes are shown as written. */
const REASON_TEXT: Record<string, string> = {
  BAR_TIMESTAMP_MAPPING_NOT_VERIFIED: "No verified per-bar timeline of the sealed dataset exists, so calendar months, quarters and years cannot be assigned. No dates are guessed.",
  NO_ALIGNED_BENCHMARK_EVIDENCE_PERSISTED_FOR_THIS_EXPERIMENT: "No benchmark series is recorded with this experiment, so benchmark-relative metrics cannot be shown.",
  BENCHMARK_ALIGNMENT_NEEDS_A_VERIFIED_BAR_CALENDAR: "A benchmark can only be aligned period by period against a verified bar timeline.",
  BENCHMARK_METRICS_NEED_DECLARED_PERIODS_PER_YEAR: "Benchmark metrics need the declared periods per year.",
  BENCHMARK_SERIES_HAS_MISSING_PERIODS: "The benchmark series has missing periods; full-period relative metrics are not computed from partial data.",
  ROLLING_ASSUMPTIONS_NOT_SUPPLIED: "Rolling analytics need your explicit assumptions. Nothing is defaulted.",
  ROLLING_ASSUMPTIONS_INCOMPLETE: "Some rolling assumptions are missing. Provide all four.",
  FREQUENCY_NEEDS_A_VERIFIED_BAR_CALENDAR: "Without a verified bar timeline only a DAILY declaration can be evaluated.",
  DECLARED_DAILY_CONTRADICTED_BY_RECORDED_BAR_SPAN: "The recorded first-to-last bar span is shorter than one calendar day per bar, so these bars cannot be daily.",
  NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT: "No trade ledger has been materialized for this experiment, so no performance evidence can be proven.",
};

export function reasonText(reason: string | null | undefined): string {
  if (!reason) return "UNAVAILABLE";
  return REASON_TEXT[reason] ?? reason.replaceAll("_", " ").toLowerCase();
}
